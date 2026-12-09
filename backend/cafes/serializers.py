from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from accounts.models import UserRole

from .models import (
    Cafe,
    CafeOperatingHour,
    CafeStaffMembership,
    CafeStatus,
    MembershipStatus,
    MenuCategory,
    MenuItem,
    SeatingSet,
)

User = get_user_model()


class OwnerSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email', 'full_name', 'role']
        read_only_fields = fields


class CafeOperatingHourSerializer(serializers.ModelSerializer):
    day_name = serializers.CharField(source='get_day_of_week_display', read_only=True)

    class Meta:
        model = CafeOperatingHour
        fields = ['id', 'day_of_week', 'day_name', 'open_time', 'close_time', 'is_closed']
        read_only_fields = ['id', 'day_name']

    def validate(self, attrs):
        is_closed = attrs.get(
            'is_closed',
            self.instance.is_closed if self.instance else False,
        )
        open_time = attrs.get(
            'open_time',
            self.instance.open_time if self.instance else None,
        )
        close_time = attrs.get(
            'close_time',
            self.instance.close_time if self.instance else None,
        )

        if is_closed:
            attrs['open_time'] = None
            attrs['close_time'] = None
            return attrs

        if open_time is None or close_time is None:
            raise serializers.ValidationError(
                'Both open_time and close_time are required when the café is not closed.'
            )
        if open_time >= close_time:
            raise serializers.ValidationError(
                {'close_time': 'Closing time must be later than opening time.'}
            )
        return attrs


class BulkOperatingHoursSerializer(serializers.Serializer):
    hours = CafeOperatingHourSerializer(many=True)

    def validate_hours(self, value):
        if not value:
            raise serializers.ValidationError('At least one operating hour entry is required.')
        if len(value) > 7:
            raise serializers.ValidationError('At most 7 weekly operating hour entries are allowed.')
        days = [item['day_of_week'] for item in value]
        if len(days) != len(set(days)):
            raise serializers.ValidationError('Duplicate day_of_week entries are not allowed.')
        return value


def _resolve_valid_owner(owner_id=None, owner_email=None, current_cafe=None):
    if owner_id is not None:
        owner = User.objects.filter(pk=owner_id).first()
    elif owner_email:
        owner = User.objects.filter(email__iexact=owner_email.strip()).first()
    else:
        raise serializers.ValidationError({'owner_id': 'An owner_id or owner_email is required.'})

    if owner is None:
        raise serializers.ValidationError({'owner_id': 'Specified owner account does not exist.'})
    if not owner.is_active:
        raise serializers.ValidationError({'owner_id': 'Assigned owner account must be active.'})
    if owner.role != UserRole.CAFE_OWNER:
        raise serializers.ValidationError({'owner_id': 'Assigned user must have the CAFE_OWNER role.'})

    existing_qs = Cafe.objects.filter(owner=owner)
    if current_cafe is not None:
        existing_qs = existing_qs.exclude(pk=current_cafe.pk)
    if existing_qs.exists():
        raise serializers.ValidationError({'owner_id': 'This owner is already assigned to another café.'})

    return owner


class AdminCafeSerializer(serializers.ModelSerializer):
    owner = OwnerSummarySerializer(read_only=True)
    owner_id = serializers.IntegerField(write_only=True, required=False)
    owner_email = serializers.EmailField(write_only=True, required=False)
    slug = serializers.SlugField(required=False, allow_blank=True)
    operating_hours = CafeOperatingHourSerializer(many=True, read_only=True)
    is_currently_open = serializers.SerializerMethodField()
    can_accept_orders = serializers.BooleanField(read_only=True)

    class Meta:
        model = Cafe
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'location',
            'contact_phone',
            'owner',
            'owner_id',
            'owner_email',
            'status',
            'is_open',
            'is_currently_open',
            'can_accept_orders',
            'supports_dine_in',
            'supports_pickup',
            'operating_hours',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'owner', 'is_currently_open', 'can_accept_orders', 'created_at', 'updated_at']

    def get_is_currently_open(self, obj) -> bool:
        return obj.is_currently_open()

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Café name cannot be blank.')
        qs = Cafe.objects.filter(name__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A café with this name already exists.')
        return cleaned

    def validate_location(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Location is required.')
        return cleaned

    def validate_slug(self, value):
        cleaned = slugify(value.strip())
        if value.strip() and not cleaned:
            raise serializers.ValidationError('Slug must contain valid URL characters.')
        if cleaned:
            qs = Cafe.objects.filter(slug=cleaned)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('A café with this slug already exists.')
        return cleaned

    def validate(self, attrs):
        owner_id = attrs.pop('owner_id', None)
        owner_email = attrs.pop('owner_email', None)

        if self.instance is None:
            attrs['owner'] = _resolve_valid_owner(
                owner_id=owner_id,
                owner_email=owner_email,
                current_cafe=None,
            )
        elif owner_id is not None or owner_email is not None:
            attrs['owner'] = _resolve_valid_owner(
                owner_id=owner_id,
                owner_email=owner_email,
                current_cafe=self.instance,
            )
        return attrs

    def create(self, validated_data):
        if not validated_data.get('slug'):
            validated_data.pop('slug', None)
        return super().create(validated_data)


class AdminCafeStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=CafeStatus.choices)


class AdminCafeOwnerReassignSerializer(serializers.Serializer):
    owner_id = serializers.IntegerField(required=False)
    owner_email = serializers.EmailField(required=False)

    def validate(self, attrs):
        cafe = self.context.get('cafe')
        attrs['owner'] = _resolve_valid_owner(
            owner_id=attrs.get('owner_id'),
            owner_email=attrs.get('owner_email'),
            current_cafe=cafe,
        )
        return attrs


class OwnerCafeSerializer(serializers.ModelSerializer):
    operating_hours = CafeOperatingHourSerializer(many=True, read_only=True)
    is_currently_open = serializers.SerializerMethodField()
    can_accept_orders = serializers.BooleanField(read_only=True)

    class Meta:
        model = Cafe
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'location',
            'contact_phone',
            'status',
            'is_open',
            'is_currently_open',
            'can_accept_orders',
            'supports_dine_in',
            'supports_pickup',
            'operating_hours',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_is_currently_open(self, obj) -> bool:
        return obj.is_currently_open()


class OwnerCafeUpdateSerializer(serializers.ModelSerializer):
    PROTECTED_FIELDS = {'owner', 'owner_id', 'owner_email', 'status', 'slug'}

    class Meta:
        model = Cafe
        fields = [
            'name',
            'description',
            'location',
            'contact_phone',
            'is_open',
            'supports_dine_in',
            'supports_pickup',
        ]

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Café name cannot be blank.')
        qs = Cafe.objects.filter(name__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A café with this name already exists.')
        return cleaned

    def validate_location(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Location cannot be blank.')
        return cleaned

    def validate(self, attrs):
        # Reject explicit attempts by an owner to escalate or alter protected fields.
        attempted_protected = self.PROTECTED_FIELDS.intersection(self.initial_data.keys())
        if attempted_protected:
            raise PermissionDenied(
                'Owners cannot modify café ownership, slug, or administrative status.'
            )
        return attrs


class OwnerAvailabilitySerializer(serializers.Serializer):
    is_open = serializers.BooleanField(required=False)
    supports_dine_in = serializers.BooleanField(required=False)
    supports_pickup = serializers.BooleanField(required=False)

    def validate(self, attrs):
        protected = {'owner', 'owner_id', 'status'}.intersection(self.initial_data.keys())
        if protected:
            raise PermissionDenied(
                'Owners cannot modify café ownership or administrative status.'
            )
        if not attrs:
            raise serializers.ValidationError(
                'Provide at least one of is_open, supports_dine_in, or supports_pickup.'
            )
        return attrs


class MenuCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuCategory
        fields = ['id', 'name', 'display_order', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Category name cannot be blank.')
        cafe = self.context['cafe']
        qs = MenuCategory.objects.filter(cafe=cafe, name__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A menu category with this name already exists for this café.')
        return cleaned


class MenuItemSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = MenuItem
        fields = [
            'id',
            'category',
            'category_name',
            'name',
            'description',
            'price',
            'prep_time_minutes',
            'is_available',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'category_name', 'created_at', 'updated_at']

    def validate_category(self, category):
        cafe = self.context['cafe']
        if category.cafe_id != cafe.id:
            raise serializers.ValidationError('Selected category does not belong to your café.')
        return category

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Menu item name cannot be blank.')
        return cleaned

    def validate_price(self, value):
        if value <= Decimal('0.00'):
            raise serializers.ValidationError('Price must be greater than zero.')
        return value

    def validate_prep_time_minutes(self, value):
        if value < 1:
            raise serializers.ValidationError('Preparation time must be at least 1 minute.')
        return value

    def validate(self, attrs):
        cafe = self.context['cafe']
        category = attrs.get('category', self.instance.category if self.instance else None)
        name = attrs.get('name', self.instance.name if self.instance else None)
        if category and category.cafe_id != cafe.id:
            raise serializers.ValidationError({'category': 'Selected category does not belong to your café.'})
        if category and name:
            qs = MenuItem.objects.filter(cafe=cafe, category=category, name__iexact=name)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'name': 'An item with this name already exists in the selected category.'}
                )
        return attrs


class SeatingSetSerializer(serializers.ModelSerializer):
    total_capacity = serializers.IntegerField(read_only=True)

    class Meta:
        model = SeatingSet
        fields = [
            'id',
            'label',
            'capacity_per_set',
            'total_sets',
            'total_capacity',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'total_capacity', 'created_at', 'updated_at']

    def validate_label(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Seating set label cannot be blank.')
        cafe = self.context['cafe']
        qs = SeatingSet.objects.filter(cafe=cafe, label__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A seating configuration with this label already exists for this café.')
        return cleaned

    def validate_capacity_per_set(self, value):
        if value < 1:
            raise serializers.ValidationError('Capacity per set must be at least 1.')
        return value

    def validate_total_sets(self, value):
        if value < 0:
            raise serializers.ValidationError('Total sets cannot be negative.')
        return value


class StaffInviteSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        cafe = self.context['cafe']
        email = attrs['email']

        worker = User.objects.filter(email__iexact=email).first()
        if worker is None or not worker.is_active or worker.role != UserRole.CAFE_WORKER:
            raise serializers.ValidationError(
                {'email': 'Only existing active users with the CAFE_WORKER role can be invited.'}
            )

        if CafeStaffMembership.objects.filter(worker=worker, status=MembershipStatus.ACTIVE).exists():
            raise serializers.ValidationError(
                {'email': 'This worker already has an active café assignment.'}
            )

        if CafeStaffMembership.objects.filter(
            cafe=cafe,
            worker=worker,
            status=MembershipStatus.PENDING,
        ).exists():
            raise serializers.ValidationError(
                {'email': 'A pending invitation already exists for this worker at your café.'}
            )

        attrs['worker'] = worker
        return attrs


class StaffMembershipSerializer(serializers.ModelSerializer):
    worker_id = serializers.IntegerField(source='worker.id', read_only=True)
    worker_email = serializers.EmailField(source='worker.email', read_only=True)
    worker_full_name = serializers.CharField(source='worker.full_name', read_only=True)
    cafe_id = serializers.IntegerField(source='cafe.id', read_only=True)
    cafe_name = serializers.CharField(source='cafe.name', read_only=True)

    class Meta:
        model = CafeStaffMembership
        fields = [
            'id',
            'cafe_id',
            'cafe_name',
            'worker_id',
            'worker_email',
            'worker_full_name',
            'status',
            'invited_at',
            'accepted_at',
            'revoked_at',
        ]
        read_only_fields = fields


class WorkerCafeSummarySerializer(serializers.ModelSerializer):
    is_currently_open = serializers.SerializerMethodField()
    can_accept_orders = serializers.BooleanField(read_only=True)
    operating_hours = CafeOperatingHourSerializer(many=True, read_only=True)

    class Meta:
        model = Cafe
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'location',
            'contact_phone',
            'status',
            'is_open',
            'is_currently_open',
            'can_accept_orders',
            'supports_dine_in',
            'supports_pickup',
            'operating_hours',
        ]
        read_only_fields = fields

    def get_is_currently_open(self, obj) -> bool:
        return obj.is_currently_open()


class WorkerMembershipSerializer(serializers.ModelSerializer):
    cafe_id = serializers.IntegerField(source='cafe.id', read_only=True)
    cafe_name = serializers.CharField(source='cafe.name', read_only=True)
    cafe_slug = serializers.SlugField(source='cafe.slug', read_only=True)
    cafe_location = serializers.CharField(source='cafe.location', read_only=True)

    class Meta:
        model = CafeStaffMembership
        fields = [
            'id',
            'cafe_id',
            'cafe_name',
            'cafe_slug',
            'cafe_location',
            'status',
            'invited_at',
            'accepted_at',
            'revoked_at',
        ]
        read_only_fields = fields


class PublicMenuItemSerializer(serializers.ModelSerializer):
    category_id = serializers.IntegerField(source='category.id', read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = MenuItem
        fields = [
            'id',
            'category_id',
            'category_name',
            'name',
            'description',
            'price',
            'prep_time_minutes',
        ]
        read_only_fields = fields


class PublicMenuCategorySerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()

    class Meta:
        model = MenuCategory
        fields = ['id', 'name', 'display_order', 'items']
        read_only_fields = fields

    def get_items(self, obj):
        available_items = obj.items.filter(is_available=True).order_by('name')
        return PublicMenuItemSerializer(available_items, many=True).data


class PublicSeatingSetSerializer(serializers.ModelSerializer):
    total_capacity = serializers.IntegerField(read_only=True)

    class Meta:
        model = SeatingSet
        fields = ['id', 'label', 'capacity_per_set', 'total_sets', 'total_capacity']
        read_only_fields = fields


class PublicCafeListSerializer(serializers.ModelSerializer):
    is_currently_open = serializers.SerializerMethodField()
    can_accept_orders = serializers.BooleanField(read_only=True)

    class Meta:
        model = Cafe
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'location',
            'contact_phone',
            'is_open',
            'is_currently_open',
            'can_accept_orders',
            'supports_dine_in',
            'supports_pickup',
        ]
        read_only_fields = fields

    def get_is_currently_open(self, obj) -> bool:
        return obj.is_currently_open()


class PublicCafeDetailSerializer(PublicCafeListSerializer):
    operating_hours = CafeOperatingHourSerializer(many=True, read_only=True)

    class Meta(PublicCafeListSerializer.Meta):
        fields = PublicCafeListSerializer.Meta.fields + ['operating_hours']
        read_only_fields = fields
