from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from accounts.models import UserRole
from accounts.permissions import IsCafeOwner, IsCafeWorker, IsSystemAdmin

from .models import Cafe, CafeStaffMembership, MembershipStatus


def get_owned_cafe_or_404(user) -> Cafe:
    """Resolve the single café owned by the authenticated CAFE_OWNER."""
    cafe = Cafe.objects.filter(owner=user).first()
    if cafe is None:
        raise NotFound(
            detail={
                'detail': 'No café is assigned to your owner account.',
                'code': 'cafe_not_assigned',
            }
        )
    return cafe


def get_active_worker_membership_or_403(user) -> CafeStaffMembership:
    """Resolve the active café membership for the authenticated CAFE_WORKER."""
    membership = (
        CafeStaffMembership.objects
        .select_related('cafe')
        .filter(worker=user, status=MembershipStatus.ACTIVE)
        .first()
    )
    if membership is None:
        raise PermissionDenied(
            detail={
                'detail': 'You do not have an active café assignment.',
                'code': 'no_active_membership',
            }
        )
    return membership


class IsAssignedCafeOwner(BasePermission):
    """
    Allows access only to authenticated CAFE_OWNER users and enforces
    object-level ownership so an owner cannot access another café's resources.
    """
    message = 'Access restricted to the owning Café Owner account.'

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.CAFE_OWNER
        )

    def has_object_permission(self, request, view, obj):
        owned_cafe = Cafe.objects.filter(owner=request.user).first()
        if owned_cafe is None:
            return False
        if isinstance(obj, Cafe):
            return obj.pk == owned_cafe.pk
        return getattr(obj, 'cafe_id', None) == owned_cafe.pk


class HasActiveCafeMembership(BasePermission):
    """
    Allows access only to authenticated CAFE_WORKER users who currently hold
    an ACTIVE CafeStaffMembership. Revoked or pending workers are denied immediately.
    """
    message = 'Access requires an active café worker membership.'

    def has_permission(self, request, view):
        if not (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.CAFE_WORKER
        ):
            return False
        return CafeStaffMembership.objects.filter(
            worker=request.user,
            status=MembershipStatus.ACTIVE,
        ).exists()

    def has_object_permission(self, request, view, obj):
        membership = (
            CafeStaffMembership.objects
            .filter(worker=request.user, status=MembershipStatus.ACTIVE)
            .first()
        )
        if membership is None:
            return False
        if isinstance(obj, Cafe):
            return obj.pk == membership.cafe_id
        return getattr(obj, 'cafe_id', None) == membership.cafe_id


__all__ = [
    'IsSystemAdmin',
    'IsCafeOwner',
    'IsCafeWorker',
    'IsAssignedCafeOwner',
    'HasActiveCafeMembership',
    'get_owned_cafe_or_404',
    'get_active_worker_membership_or_403',
]
