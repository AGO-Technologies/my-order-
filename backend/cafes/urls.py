from django.urls import path

from .views import (
    AdminCafeDetailView,
    AdminCafeListCreateView,
    AdminCafeOwnerView,
    AdminCafeStatusView,
    OwnerCafeAvailabilityView,
    OwnerCafeView,
    OwnerMenuCategoryDetailView,
    OwnerMenuCategoryListCreateView,
    OwnerMenuItemDetailView,
    OwnerMenuItemListCreateView,
    OwnerOperatingHourDayView,
    OwnerOperatingHoursView,
    OwnerSeatingDetailView,
    OwnerSeatingListCreateView,
    OwnerStaffInviteView,
    OwnerStaffListView,
    OwnerStaffRevokeView,
    PublicCafeDetailView,
    PublicCafeHoursView,
    PublicCafeListView,
    PublicCafeMenuView,
    PublicCafeSeatingView,
    WorkerCafeView,
    WorkerInvitationAcceptView,
    WorkerInvitationListView,
    WorkerMembershipView,
    WorkerMenuView,
    WorkerSeatingView,
)

urlpatterns = [
    # Administrator endpoints
    path('admin/cafes/', AdminCafeListCreateView.as_view(), name='cafe-admin-list-create'),
    path('admin/cafes/<int:pk>/', AdminCafeDetailView.as_view(), name='cafe-admin-detail'),
    path('admin/cafes/<int:pk>/status/', AdminCafeStatusView.as_view(), name='cafe-admin-status'),
    path('admin/cafes/<int:pk>/owner/', AdminCafeOwnerView.as_view(), name='cafe-admin-owner'),

    # Owner endpoints
    path('owner/cafe/', OwnerCafeView.as_view(), name='cafe-owner-detail'),
    path('owner/cafe/availability/', OwnerCafeAvailabilityView.as_view(), name='cafe-owner-availability'),
    path('owner/hours/', OwnerOperatingHoursView.as_view(), name='cafe-owner-hours'),
    path('owner/hours/<int:day_of_week>/', OwnerOperatingHourDayView.as_view(), name='cafe-owner-hour-day'),
    path('owner/menu/categories/', OwnerMenuCategoryListCreateView.as_view(), name='cafe-owner-category-list-create'),
    path('owner/menu/categories/<int:pk>/', OwnerMenuCategoryDetailView.as_view(), name='cafe-owner-category-detail'),
    path('owner/menu/items/', OwnerMenuItemListCreateView.as_view(), name='cafe-owner-item-list-create'),
    path('owner/menu/items/<int:pk>/', OwnerMenuItemDetailView.as_view(), name='cafe-owner-item-detail'),
    path('owner/seating/', OwnerSeatingListCreateView.as_view(), name='cafe-owner-seating-list-create'),
    path('owner/seating/<int:pk>/', OwnerSeatingDetailView.as_view(), name='cafe-owner-seating-detail'),
    path('owner/staff/', OwnerStaffListView.as_view(), name='cafe-owner-staff-list'),
    path('owner/staff/invite/', OwnerStaffInviteView.as_view(), name='cafe-owner-staff-invite'),
    path('owner/staff/<int:pk>/revoke/', OwnerStaffRevokeView.as_view(), name='cafe-owner-staff-revoke'),

    # Worker endpoints
    path('worker/invitations/', WorkerInvitationListView.as_view(), name='cafe-worker-invitations'),
    path('worker/invitations/<int:pk>/accept/', WorkerInvitationAcceptView.as_view(), name='cafe-worker-invitation-accept'),
    path('worker/membership/', WorkerMembershipView.as_view(), name='cafe-worker-membership'),
    path('worker/cafe/', WorkerCafeView.as_view(), name='cafe-worker-cafe'),
    path('worker/menu/', WorkerMenuView.as_view(), name='cafe-worker-menu'),
    path('worker/seating/', WorkerSeatingView.as_view(), name='cafe-worker-seating'),

    # Public / student discovery endpoints
    path('', PublicCafeListView.as_view(), name='cafe-public-list'),
    path('<int:pk>/', PublicCafeDetailView.as_view(), name='cafe-public-detail-id'),
    path('<int:pk>/menu/', PublicCafeMenuView.as_view(), name='cafe-public-menu-id'),
    path('<int:pk>/hours/', PublicCafeHoursView.as_view(), name='cafe-public-hours-id'),
    path('<int:pk>/seating/', PublicCafeSeatingView.as_view(), name='cafe-public-seating-id'),
    path('<slug:slug>/', PublicCafeDetailView.as_view(), name='cafe-public-detail-slug'),
    path('<slug:slug>/menu/', PublicCafeMenuView.as_view(), name='cafe-public-menu-slug'),
    path('<slug:slug>/hours/', PublicCafeHoursView.as_view(), name='cafe-public-hours-slug'),
    path('<slug:slug>/seating/', PublicCafeSeatingView.as_view(), name='cafe-public-seating-slug'),
]
