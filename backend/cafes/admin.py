from django.contrib import admin

from .models import (
    Cafe,
    CafeOperatingHour,
    CafeStaffMembership,
    MenuCategory,
    MenuItem,
    SeatingSet,
)


class CafeOperatingHourInline(admin.TabularInline):
    model = CafeOperatingHour
    extra = 0


class SeatingSetInline(admin.TabularInline):
    model = SeatingSet
    extra = 0


@admin.register(Cafe)
class CafeAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'slug',
        'owner',
        'status',
        'is_open',
        'supports_dine_in',
        'supports_pickup',
        'updated_at',
    )
    list_filter = ('status', 'is_open', 'supports_dine_in', 'supports_pickup')
    search_fields = ('name', 'slug', 'location', 'owner__email', 'owner__full_name')
    prepopulated_fields = {'slug': ('name',)}
    inlines = [CafeOperatingHourInline, SeatingSetInline]


@admin.register(CafeOperatingHour)
class CafeOperatingHourAdmin(admin.ModelAdmin):
    list_display = ('cafe', 'day_of_week', 'open_time', 'close_time', 'is_closed')
    list_filter = ('day_of_week', 'is_closed')
    search_fields = ('cafe__name',)


@admin.register(CafeStaffMembership)
class CafeStaffMembershipAdmin(admin.ModelAdmin):
    list_display = ('worker', 'cafe', 'status', 'invited_by', 'invited_at', 'accepted_at', 'revoked_at')
    list_filter = ('status',)
    search_fields = ('worker__email', 'worker__full_name', 'cafe__name')


@admin.register(MenuCategory)
class MenuCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'cafe', 'display_order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'cafe__name')


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ('name', 'cafe', 'category', 'price', 'prep_time_minutes', 'is_available')
    list_filter = ('is_available',)
    search_fields = ('name', 'cafe__name', 'category__name')


@admin.register(SeatingSet)
class SeatingSetAdmin(admin.ModelAdmin):
    list_display = ('label', 'cafe', 'capacity_per_set', 'total_sets', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('label', 'cafe__name')
