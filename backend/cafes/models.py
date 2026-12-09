from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from accounts.models import UserRole

CAMPUS_TIMEZONE = ZoneInfo('Africa/Addis_Ababa')


class CafeStatus(models.TextChoices):
    ACTIVE = 'ACTIVE', 'Active'
    INACTIVE = 'INACTIVE', 'Inactive'
    SUSPENDED = 'SUSPENDED', 'Suspended'


class DayOfWeek(models.IntegerChoices):
    MONDAY = 0, 'Monday'
    TUESDAY = 1, 'Tuesday'
    WEDNESDAY = 2, 'Wednesday'
    THURSDAY = 3, 'Thursday'
    FRIDAY = 4, 'Friday'
    SATURDAY = 5, 'Saturday'
    SUNDAY = 6, 'Sunday'


class MembershipStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending'
    ACTIVE = 'ACTIVE', 'Active'
    REVOKED = 'REVOKED', 'Revoked'


class Cafe(models.Model):
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=20, blank=True)

    # MVP rule: one owner manages one café; only CAFE_OWNER accounts may own a café.
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='owned_cafe',
    )

    status = models.CharField(
        max_length=20,
        choices=CafeStatus.choices,
        default=CafeStatus.ACTIVE,
        db_index=True,
    )
    is_open = models.BooleanField(default=True)
    supports_dine_in = models.BooleanField(default=True)
    supports_pickup = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Café'
        verbose_name_plural = 'Cafés'

    def __str__(self):
        return f"{self.name} ({self.status})"

    def clean(self):
        super().clean()
        if self.owner_id:
            if self.owner.role != UserRole.CAFE_OWNER:
                raise ValidationError({'owner': 'Assigned owner must have the CAFE_OWNER role.'})
            if not self.owner.is_active:
                raise ValidationError({'owner': 'Assigned owner account must be active.'})

    def _generate_unique_slug(self) -> str:
        base_slug = slugify(self.name) or 'cafe'
        candidate = base_slug
        counter = 2
        while Cafe.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
            candidate = f"{base_slug}-{counter}"
            counter += 1
        return candidate

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    def is_within_operating_hours(self, at_dt=None) -> bool:
        """
        Evaluate weekly operating hours in Africa/Addis_Ababa local campus time.
        If no schedule rows have been configured yet, schedule does not block open status;
        once any operating hour is configured, the current local day must be open and in range.
        """
        if not self.operating_hours.exists():
            return True

        dt = at_dt or timezone.now()
        if timezone.is_naive(dt):
            dt = dt.replace(tzinfo=ZoneInfo('UTC'))
        local_dt = dt.astimezone(CAMPUS_TIMEZONE)

        day_hour = self.operating_hours.filter(day_of_week=local_dt.weekday()).first()
        if not day_hour or day_hour.is_closed:
            return False
        if day_hour.open_time is None or day_hour.close_time is None:
            return False

        local_time = local_dt.time()
        return day_hour.open_time <= local_time < day_hour.close_time

    def is_currently_open(self, at_dt=None) -> bool:
        return (
            self.status == CafeStatus.ACTIVE
            and self.is_open
            and self.is_within_operating_hours(at_dt=at_dt)
        )

    @property
    def can_accept_orders(self) -> bool:
        return (
            self.is_currently_open()
            and (self.supports_dine_in or self.supports_pickup)
        )


class CafeOperatingHour(models.Model):
    cafe = models.ForeignKey(
        Cafe,
        on_delete=models.CASCADE,
        related_name='operating_hours',
    )
    day_of_week = models.PositiveSmallIntegerField(choices=DayOfWeek.choices)
    open_time = models.TimeField(null=True, blank=True)
    close_time = models.TimeField(null=True, blank=True)
    is_closed = models.BooleanField(default=False)

    class Meta:
        ordering = ['day_of_week']
        constraints = [
            models.UniqueConstraint(
                fields=['cafe', 'day_of_week'],
                name='unique_cafe_operating_day',
            ),
            models.CheckConstraint(
                condition=Q(day_of_week__gte=0, day_of_week__lte=6),
                name='operating_day_valid_range',
            ),
        ]

    def __str__(self):
        day_label = self.get_day_of_week_display()
        if self.is_closed:
            return f"{self.cafe.name} - {day_label}: Closed"
        return f"{self.cafe.name} - {day_label}: {self.open_time} - {self.close_time}"

    def clean(self):
        super().clean()
        if self.is_closed:
            return
        if self.open_time is None or self.close_time is None:
            raise ValidationError('Both open_time and close_time are required when day is not closed.')
        if self.open_time >= self.close_time:
            raise ValidationError('open_time must be earlier than close_time.')


class CafeStaffMembership(models.Model):
    cafe = models.ForeignKey(
        Cafe,
        on_delete=models.CASCADE,
        related_name='staff_memberships',
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='cafe_memberships',
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_cafe_invitations',
    )
    status = models.CharField(
        max_length=20,
        choices=MembershipStatus.choices,
        default=MembershipStatus.PENDING,
        db_index=True,
    )
    invited_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-invited_at']
        constraints = [
            # Enforce at most one active café assignment per worker in the database.
            models.UniqueConstraint(
                fields=['worker'],
                condition=Q(status='ACTIVE'),
                name='unique_active_cafe_per_worker',
            ),
            # Prevent duplicate open (PENDING or ACTIVE) memberships for the same café/worker pair.
            models.UniqueConstraint(
                fields=['cafe', 'worker'],
                condition=Q(status__in=['PENDING', 'ACTIVE']),
                name='unique_open_membership_per_cafe_worker',
            ),
        ]

    def __str__(self):
        return f"{self.worker.email} -> {self.cafe.name} ({self.status})"

    def clean(self):
        super().clean()
        if self.worker_id:
            if self.worker.role != UserRole.CAFE_WORKER:
                raise ValidationError({'worker': 'Only users with the CAFE_WORKER role can be assigned.'})
            if self.status in (MembershipStatus.PENDING, MembershipStatus.ACTIVE) and not self.worker.is_active:
                raise ValidationError({'worker': 'Worker account must be active.'})


class MenuCategory(models.Model):
    cafe = models.ForeignKey(
        Cafe,
        on_delete=models.CASCADE,
        related_name='menu_categories',
    )
    name = models.CharField(max_length=100)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Menu Categories'
        constraints = [
            models.UniqueConstraint(
                fields=['cafe', 'name'],
                name='unique_menu_category_per_cafe',
            ),
        ]

    def __str__(self):
        return f"{self.cafe.name} - {self.name}"


class MenuItem(models.Model):
    cafe = models.ForeignKey(
        Cafe,
        on_delete=models.CASCADE,
        related_name='menu_items',
    )
    category = models.ForeignKey(
        MenuCategory,
        on_delete=models.CASCADE,
        related_name='items',
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    prep_time_minutes = models.PositiveIntegerField(default=10)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category__display_order', 'name']
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=Decimal('0.00')),
                name='menu_item_price_gt_zero',
            ),
            models.CheckConstraint(
                condition=Q(prep_time_minutes__gte=1),
                name='menu_item_prep_time_gte_one',
            ),
            models.UniqueConstraint(
                fields=['cafe', 'category', 'name'],
                name='unique_menu_item_per_category',
            ),
        ]

    def __str__(self):
        return f"{self.cafe.name} - {self.name} ({self.price})"

    def clean(self):
        super().clean()
        if self.category_id and self.cafe_id and self.category.cafe_id != self.cafe_id:
            raise ValidationError({'category': 'Menu category must belong to the same café.'})
        if self.price is not None and self.price <= Decimal('0.00'):
            raise ValidationError({'price': 'Price must be greater than zero.'})
        if self.prep_time_minutes is not None and self.prep_time_minutes < 1:
            raise ValidationError({'prep_time_minutes': 'Preparation time must be at least 1 minute.'})


class SeatingSet(models.Model):
    cafe = models.ForeignKey(
        Cafe,
        on_delete=models.CASCADE,
        related_name='seating_sets',
    )
    label = models.CharField(max_length=100)
    capacity_per_set = models.PositiveIntegerField()
    total_sets = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['capacity_per_set', 'label']
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity_per_set__gte=1),
                name='seating_capacity_gte_one',
            ),
            models.CheckConstraint(
                condition=Q(total_sets__gte=0),
                name='seating_total_sets_gte_zero',
            ),
            models.UniqueConstraint(
                fields=['cafe', 'label'],
                name='unique_seating_label_per_cafe',
            ),
        ]

    def __str__(self):
        return f"{self.cafe.name} - {self.label} ({self.capacity_per_set}x{self.total_sets})"

    @property
    def total_capacity(self) -> int:
        if not self.is_active:
            return 0
        return self.capacity_per_set * self.total_sets

    def clean(self):
        super().clean()
        if self.capacity_per_set is not None and self.capacity_per_set < 1:
            raise ValidationError({'capacity_per_set': 'Capacity per set must be at least 1.'})
        if self.total_sets is not None and self.total_sets < 0:
            raise ValidationError({'total_sets': 'Total sets cannot be negative.'})
