from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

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
from .permissions import (
    HasActiveCafeMembership,
    IsAssignedCafeOwner,
    IsCafeWorker,
    IsSystemAdmin,
    get_active_worker_membership_or_403,
    get_owned_cafe_or_404,
)
from .serializers import (
    AdminCafeOwnerReassignSerializer,
    AdminCafeSerializer,
    AdminCafeStatusSerializer,
    BulkOperatingHoursSerializer,
    CafeOperatingHourSerializer,
    MenuCategorySerializer,
    MenuItemSerializer,
    OwnerAvailabilitySerializer,
    OwnerCafeSerializer,
    OwnerCafeUpdateSerializer,
    PublicCafeDetailSerializer,
    PublicCafeListSerializer,
    PublicMenuCategorySerializer,
    PublicSeatingSetSerializer,
    SeatingSetSerializer,
    StaffInviteSerializer,
    StaffMembershipSerializer,
    WorkerCafeSummarySerializer,
    WorkerMembershipSerializer,
)


# ---------------------------------------------------------------------------
# Administrator Views
# ---------------------------------------------------------------------------

class AdminCafeListCreateView(APIView):
    permission_classes = [IsSystemAdmin]

    def get(self, request):
        cafes = Cafe.objects.select_related('owner').prefetch_related('operating_hours').all()
        serializer = AdminCafeSerializer(cafes, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = AdminCafeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cafe = serializer.save()
        return Response(AdminCafeSerializer(cafe).data, status=status.HTTP_201_CREATED)


class AdminCafeDetailView(APIView):
    permission_classes = [IsSystemAdmin]

    def get(self, request, pk):
        cafe = get_object_or_404(
            Cafe.objects.select_related('owner').prefetch_related('operating_hours'),
            pk=pk,
        )
        return Response(AdminCafeSerializer(cafe).data)

    def patch(self, request, pk):
        cafe = get_object_or_404(Cafe, pk=pk)
        serializer = AdminCafeSerializer(cafe, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cafe = serializer.save()
        return Response(AdminCafeSerializer(cafe).data)


class AdminCafeStatusView(APIView):
    permission_classes = [IsSystemAdmin]

    def patch(self, request, pk):
        cafe = get_object_or_404(Cafe, pk=pk)
        serializer = AdminCafeStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cafe.status = serializer.validated_data['status']
        cafe.save(update_fields=['status', 'updated_at'])
        return Response(AdminCafeSerializer(cafe).data)


class AdminCafeOwnerView(APIView):
    permission_classes = [IsSystemAdmin]

    def patch(self, request, pk):
        cafe = get_object_or_404(Cafe, pk=pk)
        serializer = AdminCafeOwnerReassignSerializer(
            data=request.data,
            context={'cafe': cafe},
        )
        serializer.is_valid(raise_exception=True)
        cafe.owner = serializer.validated_data['owner']
        cafe.save(update_fields=['owner', 'updated_at'])
        return Response(AdminCafeSerializer(cafe).data)


# ---------------------------------------------------------------------------
# Café Owner Views
# ---------------------------------------------------------------------------

class OwnerCafeView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        return Response(OwnerCafeSerializer(cafe).data)

    def patch(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = OwnerCafeUpdateSerializer(cafe, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cafe = serializer.save()
        return Response(OwnerCafeSerializer(cafe).data)


class OwnerCafeAvailabilityView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def patch(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = OwnerAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        update_fields = ['updated_at']
        for field in ('is_open', 'supports_dine_in', 'supports_pickup'):
            if field in serializer.validated_data:
                setattr(cafe, field, serializer.validated_data[field])
                update_fields.append(field)
        cafe.save(update_fields=update_fields)
        return Response(OwnerCafeSerializer(cafe).data)


class OwnerOperatingHoursView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        hours = cafe.operating_hours.all()
        return Response(CafeOperatingHourSerializer(hours, many=True).data)

    def put(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = BulkOperatingHoursSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            CafeOperatingHour.objects.filter(cafe=cafe).delete()
            created = [
                CafeOperatingHour(
                    cafe=cafe,
                    day_of_week=entry['day_of_week'],
                    open_time=entry.get('open_time'),
                    close_time=entry.get('close_time'),
                    is_closed=entry.get('is_closed', False),
                )
                for entry in serializer.validated_data['hours']
            ]
            CafeOperatingHour.objects.bulk_create(created)

        hours = cafe.operating_hours.all()
        return Response(CafeOperatingHourSerializer(hours, many=True).data)


class OwnerOperatingHourDayView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def patch(self, request, day_of_week):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        if day_of_week < 0 or day_of_week > 6:
            return Response(
                {'day_of_week': 'Day of week must be between 0 (Monday) and 6 (Sunday).'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instance = CafeOperatingHour.objects.filter(cafe=cafe, day_of_week=day_of_week).first()
        payload = request.data.copy()
        payload['day_of_week'] = day_of_week
        serializer = CafeOperatingHourSerializer(instance=instance, data=payload, partial=bool(instance))
        serializer.is_valid(raise_exception=True)
        hour_obj = serializer.save(cafe=cafe, day_of_week=day_of_week)
        return Response(CafeOperatingHourSerializer(hour_obj).data)


class OwnerMenuCategoryListCreateView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        categories = cafe.menu_categories.all()
        return Response(MenuCategorySerializer(categories, many=True).data)

    def post(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = MenuCategorySerializer(data=request.data, context={'cafe': cafe})
        serializer.is_valid(raise_exception=True)
        category = serializer.save(cafe=cafe)
        return Response(MenuCategorySerializer(category).data, status=status.HTTP_201_CREATED)


class OwnerMenuCategoryDetailView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request, pk):
        get_owned_cafe_or_404(request.user)
        category = get_object_or_404(MenuCategory, pk=pk)
        self.check_object_permissions(request, category)
        return Response(MenuCategorySerializer(category).data)

    def patch(self, request, pk):
        cafe = get_owned_cafe_or_404(request.user)
        category = get_object_or_404(MenuCategory, pk=pk)
        self.check_object_permissions(request, category)
        serializer = MenuCategorySerializer(
            category,
            data=request.data,
            partial=True,
            context={'cafe': cafe},
        )
        serializer.is_valid(raise_exception=True)
        category = serializer.save()
        return Response(MenuCategorySerializer(category).data)

    def delete(self, request, pk):
        get_owned_cafe_or_404(request.user)
        category = get_object_or_404(MenuCategory, pk=pk)
        self.check_object_permissions(request, category)
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class OwnerMenuItemListCreateView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        items = cafe.menu_items.select_related('category').all()
        return Response(MenuItemSerializer(items, many=True).data)

    def post(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = MenuItemSerializer(data=request.data, context={'cafe': cafe})
        serializer.is_valid(raise_exception=True)
        item = serializer.save(cafe=cafe)
        return Response(MenuItemSerializer(item).data, status=status.HTTP_201_CREATED)


class OwnerMenuItemDetailView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request, pk):
        get_owned_cafe_or_404(request.user)
        item = get_object_or_404(MenuItem.objects.select_related('category'), pk=pk)
        self.check_object_permissions(request, item)
        return Response(MenuItemSerializer(item).data)

    def patch(self, request, pk):
        cafe = get_owned_cafe_or_404(request.user)
        item = get_object_or_404(MenuItem.objects.select_related('category'), pk=pk)
        self.check_object_permissions(request, item)
        serializer = MenuItemSerializer(
            item,
            data=request.data,
            partial=True,
            context={'cafe': cafe},
        )
        serializer.is_valid(raise_exception=True)
        item = serializer.save()
        return Response(MenuItemSerializer(item).data)

    def delete(self, request, pk):
        get_owned_cafe_or_404(request.user)
        item = get_object_or_404(MenuItem, pk=pk)
        self.check_object_permissions(request, item)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class OwnerSeatingListCreateView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        seating_sets = cafe.seating_sets.all()
        return Response(SeatingSetSerializer(seating_sets, many=True).data)

    def post(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = SeatingSetSerializer(data=request.data, context={'cafe': cafe})
        serializer.is_valid(raise_exception=True)
        seating_set = serializer.save(cafe=cafe)
        return Response(SeatingSetSerializer(seating_set).data, status=status.HTTP_201_CREATED)


class OwnerSeatingDetailView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request, pk):
        get_owned_cafe_or_404(request.user)
        seating_set = get_object_or_404(SeatingSet, pk=pk)
        self.check_object_permissions(request, seating_set)
        return Response(SeatingSetSerializer(seating_set).data)

    def patch(self, request, pk):
        cafe = get_owned_cafe_or_404(request.user)
        seating_set = get_object_or_404(SeatingSet, pk=pk)
        self.check_object_permissions(request, seating_set)
        serializer = SeatingSetSerializer(
            seating_set,
            data=request.data,
            partial=True,
            context={'cafe': cafe},
        )
        serializer.is_valid(raise_exception=True)
        seating_set = serializer.save()
        return Response(SeatingSetSerializer(seating_set).data)

    def delete(self, request, pk):
        get_owned_cafe_or_404(request.user)
        seating_set = get_object_or_404(SeatingSet, pk=pk)
        self.check_object_permissions(request, seating_set)
        seating_set.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class OwnerStaffListView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def get(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        memberships = cafe.staff_memberships.select_related('worker', 'cafe').all()
        return Response(StaffMembershipSerializer(memberships, many=True).data)


class OwnerStaffInviteView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def post(self, request):
        cafe = get_owned_cafe_or_404(request.user)
        self.check_object_permissions(request, cafe)
        serializer = StaffInviteSerializer(data=request.data, context={'cafe': cafe})
        serializer.is_valid(raise_exception=True)

        worker = serializer.validated_data['worker']
        try:
            membership = CafeStaffMembership.objects.create(
                cafe=cafe,
                worker=worker,
                invited_by=request.user,
                status=MembershipStatus.PENDING,
            )
        except IntegrityError:
            return Response(
                {'detail': 'A pending or active membership already exists for this worker.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(StaffMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class OwnerStaffRevokeView(APIView):
    permission_classes = [IsAssignedCafeOwner]

    def post(self, request, pk):
        get_owned_cafe_or_404(request.user)
        membership = get_object_or_404(
            CafeStaffMembership.objects.select_related('worker', 'cafe'),
            pk=pk,
        )
        self.check_object_permissions(request, membership)

        if membership.status == MembershipStatus.REVOKED:
            return Response(
                {'detail': 'This membership is already revoked.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        membership.status = MembershipStatus.REVOKED
        membership.revoked_at = timezone.now()
        membership.save(update_fields=['status', 'revoked_at', 'updated_at'])
        return Response(StaffMembershipSerializer(membership).data)


# ---------------------------------------------------------------------------
# Café Worker Views
# ---------------------------------------------------------------------------

class WorkerInvitationListView(APIView):
    permission_classes = [IsCafeWorker]

    def get(self, request):
        memberships = (
            CafeStaffMembership.objects
            .select_related('cafe')
            .filter(worker=request.user, status=MembershipStatus.PENDING)
        )
        return Response(WorkerMembershipSerializer(memberships, many=True).data)


class WorkerInvitationAcceptView(APIView):
    permission_classes = [IsCafeWorker]

    def post(self, request, pk):
        membership = get_object_or_404(
            CafeStaffMembership.objects.select_related('cafe'),
            pk=pk,
        )
        if membership.worker_id != request.user.id:
            return Response(
                {'detail': 'You do not have permission to accept this invitation.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if membership.status != MembershipStatus.PENDING:
            return Response(
                {'detail': f'Cannot accept an invitation with status {membership.status}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            if CafeStaffMembership.objects.filter(
                worker=request.user,
                status=MembershipStatus.ACTIVE,
            ).exists():
                return Response(
                    {'detail': 'You already have an active café assignment.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                membership.status = MembershipStatus.ACTIVE
                membership.accepted_at = timezone.now()
                membership.save(update_fields=['status', 'accepted_at', 'updated_at'])
            except IntegrityError:
                return Response(
                    {'detail': 'You already have an active café assignment.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        return Response(WorkerMembershipSerializer(membership).data)


class WorkerMembershipView(APIView):
    permission_classes = [HasActiveCafeMembership]

    def get(self, request):
        membership = get_active_worker_membership_or_403(request.user)
        return Response(WorkerMembershipSerializer(membership).data)


class WorkerCafeView(APIView):
    permission_classes = [HasActiveCafeMembership]

    def get(self, request):
        membership = get_active_worker_membership_or_403(request.user)
        cafe = (
            Cafe.objects
            .prefetch_related('operating_hours')
            .get(pk=membership.cafe_id)
        )
        return Response(WorkerCafeSummarySerializer(cafe).data)


class WorkerMenuView(APIView):
    permission_classes = [HasActiveCafeMembership]

    def get(self, request):
        membership = get_active_worker_membership_or_403(request.user)
        categories = (
            MenuCategory.objects
            .filter(cafe_id=membership.cafe_id, is_active=True)
            .prefetch_related('items')
        )
        return Response(PublicMenuCategorySerializer(categories, many=True).data)


class WorkerSeatingView(APIView):
    permission_classes = [HasActiveCafeMembership]

    def get(self, request):
        membership = get_active_worker_membership_or_403(request.user)
        seating_sets = SeatingSet.objects.filter(cafe_id=membership.cafe_id)
        return Response(SeatingSetSerializer(seating_sets, many=True).data)


# ---------------------------------------------------------------------------
# Public / Student Discovery Views
# ---------------------------------------------------------------------------

def _get_active_cafe_by_lookup(pk=None, slug=None) -> Cafe:
    qs = Cafe.objects.prefetch_related('operating_hours').filter(status=CafeStatus.ACTIVE)
    if pk is not None:
        return get_object_or_404(qs, pk=pk)
    return get_object_or_404(qs, slug=slug)


class PublicCafeListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        cafes = (
            Cafe.objects
            .filter(status=CafeStatus.ACTIVE)
            .prefetch_related('operating_hours')
        )
        return Response(PublicCafeListSerializer(cafes, many=True).data)


class PublicCafeDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk=None, slug=None):
        cafe = _get_active_cafe_by_lookup(pk=pk, slug=slug)
        return Response(PublicCafeDetailSerializer(cafe).data)


class PublicCafeMenuView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk=None, slug=None):
        cafe = _get_active_cafe_by_lookup(pk=pk, slug=slug)
        categories = (
            MenuCategory.objects
            .filter(cafe=cafe, is_active=True)
            .prefetch_related('items')
        )
        return Response(PublicMenuCategorySerializer(categories, many=True).data)


class PublicCafeHoursView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk=None, slug=None):
        cafe = _get_active_cafe_by_lookup(pk=pk, slug=slug)
        return Response({
            'cafe_id': cafe.id,
            'is_open': cafe.is_open,
            'is_currently_open': cafe.is_currently_open(),
            'can_accept_orders': cafe.can_accept_orders,
            'supports_dine_in': cafe.supports_dine_in,
            'supports_pickup': cafe.supports_pickup,
            'operating_hours': PublicCafeDetailSerializer(cafe).data['operating_hours'],
        })


class PublicCafeSeatingView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk=None, slug=None):
        cafe = _get_active_cafe_by_lookup(pk=pk, slug=slug)
        seating_sets = cafe.seating_sets.filter(is_active=True)
        return Response(PublicSeatingSetSerializer(seating_sets, many=True).data)
