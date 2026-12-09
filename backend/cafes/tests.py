from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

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


def _auth_client(user, enforce_csrf=False):
    client = APIClient(enforce_csrf_checks=enforce_csrf)
    token = RefreshToken.for_user(user).access_token
    client.cookies['access_token'] = str(token)
    return client


class CafeFoundationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email='sysadmin@gmail.com',
            full_name='System Admin',
            password='SecureP@ssword123',
            role=UserRole.ADMIN,
        )
        self.owner1 = User.objects.create_user(
            email='owner1@gmail.com',
            full_name='Owner One',
            password='SecureP@ssword123',
            role=UserRole.CAFE_OWNER,
        )
        self.owner2 = User.objects.create_user(
            email='owner2@gmail.com',
            full_name='Owner Two',
            password='SecureP@ssword123',
            role=UserRole.CAFE_OWNER,
        )
        self.owner_unassigned = User.objects.create_user(
            email='owner.free@gmail.com',
            full_name='Unassigned Owner',
            password='SecureP@ssword123',
            role=UserRole.CAFE_OWNER,
        )
        self.worker1 = User.objects.create_user(
            email='worker1@gmail.com',
            full_name='Worker One',
            password='SecureP@ssword123',
            role=UserRole.CAFE_WORKER,
        )
        self.worker2 = User.objects.create_user(
            email='worker2@gmail.com',
            full_name='Worker Two',
            password='SecureP@ssword123',
            role=UserRole.CAFE_WORKER,
        )
        self.customer = User.objects.create_user(
            email='student1@gmail.com',
            full_name='Student One',
            password='SecureP@ssword123',
            role=UserRole.CUSTOMER,
            student_id='RU1122/19',
        )

        self.cafe1 = Cafe.objects.create(
            name='Blue Nile Cafe',
            description='Campus coffee and breakfast',
            location='Zone 1',
            contact_phone='0911000111',
            owner=self.owner1,
            status=CafeStatus.ACTIVE,
        )
        self.cafe2 = Cafe.objects.create(
            name='Awash Bistro',
            description='Lunch and juice bar',
            location='Zone 2',
            contact_phone='0911000222',
            owner=self.owner2,
            status=CafeStatus.ACTIVE,
        )

    # -----------------------------------------------------------------------
    # Administrator tests
    # -----------------------------------------------------------------------

    def test_only_admin_can_register_cafe(self):
        payload = {
            'name': 'Tana Express',
            'location': 'Zone 3',
            'owner_id': self.owner_unassigned.id,
        }
        # Unauthenticated
        anon = APIClient()
        self.assertEqual(anon.post('/api/cafes/admin/cafes/', payload, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        # Non-admin roles
        for non_admin in (self.customer, self.owner1, self.worker1):
            client = _auth_client(non_admin)
            resp = client.post('/api/cafes/admin/cafes/', payload, format='json')
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        # Admin succeeds
        admin_client = _auth_client(self.admin)
        resp = admin_client.post('/api/cafes/admin/cafes/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['slug'], 'tana-express')
        self.assertEqual(resp.data['owner']['id'], self.owner_unassigned.id)

    def test_admin_rejects_invalid_owner_roles(self):
        admin_client = _auth_client(self.admin)
        for bad_user in (self.customer, self.worker1, self.admin):
            resp = admin_client.post(
                '/api/cafes/admin/cafes/',
                {
                    'name': f'Cafe-{bad_user.id}',
                    'location': 'Zone 1',
                    'owner_id': bad_user.id,
                },
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('owner_id', resp.data)

    def test_owner_cannot_be_assigned_to_multiple_cafes(self):
        admin_client = _auth_client(self.admin)
        resp = admin_client.post(
            '/api/cafes/admin/cafes/',
            {
                'name': 'Duplicate Owner Cafe',
                'location': 'Zone 4',
                'owner_id': self.owner1.id,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('owner_id', resp.data)

        # Database constraint also enforces 1-to-1 ownership
        with self.assertRaises(IntegrityError):
            Cafe.objects.create(
                name='DB Level Duplicate Cafe',
                slug='db-level-duplicate-cafe',
                location='Zone 4',
                owner=self.owner1,
            )

    def test_admin_status_changes_and_ownership_reassignment_protected(self):
        owner_client = _auth_client(self.owner1)
        resp = owner_client.patch(
            f'/api/cafes/admin/cafes/{self.cafe1.id}/status/',
            {'status': CafeStatus.SUSPENDED},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        admin_client = _auth_client(self.admin)
        resp = admin_client.patch(
            f'/api/cafes/admin/cafes/{self.cafe1.id}/status/',
            {'status': CafeStatus.SUSPENDED},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.cafe1.refresh_from_db()
        self.assertEqual(self.cafe1.status, CafeStatus.SUSPENDED)
        self.assertFalse(self.cafe1.can_accept_orders)

        # Safe reassignment to unassigned CAFE_OWNER
        reassign_resp = admin_client.patch(
            f'/api/cafes/admin/cafes/{self.cafe1.id}/owner/',
            {'owner_id': self.owner_unassigned.id},
            format='json',
        )
        self.assertEqual(reassign_resp.status_code, status.HTTP_200_OK)
        self.cafe1.refresh_from_db()
        self.assertEqual(self.cafe1.owner_id, self.owner_unassigned.id)

    # -----------------------------------------------------------------------
    # Owner tests
    # -----------------------------------------------------------------------

    def test_owner_can_manage_own_cafe_profile_and_availability(self):
        client = _auth_client(self.owner1)
        resp = client.get('/api/cafes/owner/cafe/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['id'], self.cafe1.id)

        patch_resp = client.patch(
            '/api/cafes/owner/cafe/',
            {'description': 'Updated campus menu', 'is_open': False},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.cafe1.refresh_from_db()
        self.assertFalse(self.cafe1.is_open)
        # Operational closure must not change administrative status
        self.assertEqual(self.cafe1.status, CafeStatus.ACTIVE)

        avail_resp = client.patch(
            '/api/cafes/owner/cafe/availability/',
            {'is_open': True, 'supports_dine_in': True, 'supports_pickup': False},
            format='json',
        )
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        self.cafe1.refresh_from_db()
        self.assertTrue(self.cafe1.is_open)
        self.assertFalse(self.cafe1.supports_pickup)

    def test_unassigned_owner_receives_controlled_404(self):
        client = _auth_client(self.owner_unassigned)
        resp = client.get('/api/cafes/owner/cafe/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(resp.data['code'], 'cafe_not_assigned')

    def test_owner_cannot_change_ownership_or_administrative_status(self):
        client = _auth_client(self.owner1)
        resp_status = client.patch(
            '/api/cafes/owner/cafe/',
            {'status': CafeStatus.SUSPENDED},
            format='json',
        )
        self.assertEqual(resp_status.status_code, status.HTTP_403_FORBIDDEN)

        resp_owner = client.patch(
            '/api/cafes/owner/cafe/',
            {'owner_id': self.owner_unassigned.id},
            format='json',
        )
        self.assertEqual(resp_owner.status_code, status.HTTP_403_FORBIDDEN)

        self.cafe1.refresh_from_db()
        self.assertEqual(self.cafe1.status, CafeStatus.ACTIVE)
        self.assertEqual(self.cafe1.owner_id, self.owner1.id)

    def test_owner_cannot_access_another_cafe_resources(self):
        cat2 = MenuCategory.objects.create(cafe=self.cafe2, name='Juice')
        item2 = MenuItem.objects.create(
            cafe=self.cafe2,
            category=cat2,
            name='Mango Juice',
            price=Decimal('60.00'),
        )
        seat2 = SeatingSet.objects.create(
            cafe=self.cafe2,
            label='4-Seat Set',
            capacity_per_set=4,
            total_sets=5,
        )
        membership2 = CafeStaffMembership.objects.create(
            cafe=self.cafe2,
            worker=self.worker2,
            invited_by=self.owner2,
            status=MembershipStatus.ACTIVE,
        )

        owner1_client = _auth_client(self.owner1)
        self.assertEqual(
            owner1_client.patch(f'/api/cafes/owner/menu/categories/{cat2.id}/', {'name': 'Hacked'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            owner1_client.patch(f'/api/cafes/owner/menu/items/{item2.id}/', {'price': '1.00'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            owner1_client.delete(f'/api/cafes/owner/seating/{seat2.id}/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            owner1_client.post(f'/api/cafes/owner/staff/{membership2.id}/revoke/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_owner_can_manage_hours_menu_and_seating(self):
        client = _auth_client(self.owner1)

        # Operating hours (bulk PUT)
        hours_resp = client.put(
            '/api/cafes/owner/hours/',
            {
                'hours': [
                    {'day_of_week': 0, 'open_time': '07:00', 'close_time': '19:00', 'is_closed': False},
                    {'day_of_week': 6, 'is_closed': True},
                ]
            },
            format='json',
        )
        self.assertEqual(hours_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(self.cafe1.operating_hours.count(), 2)

        # Africa/Addis_Ababa local time interpretation (UTC+3):
        # Monday 04:30 UTC is Monday 07:30 Addis Ababa -> open
        utc_open = datetime(2026, 12, 7, 4, 30, tzinfo=ZoneInfo('UTC'))
        self.assertTrue(self.cafe1.is_currently_open(at_dt=utc_open))
        # Monday 03:30 UTC is Monday 06:30 Addis Ababa -> before 07:00 open_time -> closed
        utc_early = datetime(2026, 12, 7, 3, 30, tzinfo=ZoneInfo('UTC'))
        self.assertFalse(self.cafe1.is_currently_open(at_dt=utc_early))
        # Sunday closed day
        utc_sunday = datetime(2026, 12, 13, 10, 0, tzinfo=ZoneInfo('UTC'))
        self.assertFalse(self.cafe1.is_currently_open(at_dt=utc_sunday))

        # Menu category & item
        cat_resp = client.post(
            '/api/cafes/owner/menu/categories/',
            {'name': 'Hot Drinks', 'display_order': 1},
            format='json',
        )
        self.assertEqual(cat_resp.status_code, status.HTTP_201_CREATED)
        cat_id = cat_resp.data['id']

        item_resp = client.post(
            '/api/cafes/owner/menu/items/',
            {
                'category': cat_id,
                'name': 'Macchiato',
                'description': 'Double shot espresso with steamed milk',
                'price': '45.50',
                'prep_time_minutes': 5,
            },
            format='json',
        )
        self.assertEqual(item_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(item_resp.data['price'], '45.50')

        # Seating configuration
        seat_resp = client.post(
            '/api/cafes/owner/seating/',
            {'label': '4-Seat Set', 'capacity_per_set': 4, 'total_sets': 6},
            format='json',
        )
        self.assertEqual(seat_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(seat_resp.data['total_capacity'], 24)

    # -----------------------------------------------------------------------
    # Worker invitation and membership tests
    # -----------------------------------------------------------------------

    def test_only_cafe_worker_role_can_be_invited(self):
        owner_client = _auth_client(self.owner1)
        for non_worker in (self.customer, self.owner2, self.admin):
            resp = owner_client.post(
                '/api/cafes/owner/staff/invite/',
                {'email': non_worker.email},
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Nonexistent email rejected
        resp_missing = owner_client.post(
            '/api/cafes/owner/staff/invite/',
            {'email': 'nobody@gmail.com'},
            format='json',
        )
        self.assertEqual(resp_missing.status_code, status.HTTP_400_BAD_REQUEST)

    def test_worker_invitation_accept_single_active_and_revoke_flow(self):
        owner1_client = _auth_client(self.owner1)
        owner2_client = _auth_client(self.owner2)
        worker_client = _auth_client(self.worker1)
        other_worker_client = _auth_client(self.worker2)

        # Invite worker1 to both cafes while PENDING
        inv1 = owner1_client.post(
            '/api/cafes/owner/staff/invite/',
            {'email': self.worker1.email},
            format='json',
        )
        self.assertEqual(inv1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(inv1.data['status'], MembershipStatus.PENDING)
        inv1_id = inv1.data['id']

        inv2 = owner2_client.post(
            '/api/cafes/owner/staff/invite/',
            {'email': self.worker1.email},
            format='json',
        )
        self.assertEqual(inv2.status_code, status.HTTP_201_CREATED)
        inv2_id = inv2.data['id']

        # Before acceptance, worker1 has no active café access
        self.assertEqual(worker_client.get('/api/cafes/worker/cafe/').status_code, status.HTTP_403_FORBIDDEN)

        # Worker2 cannot accept Worker1's invitation
        self.assertEqual(
            other_worker_client.post(f'/api/cafes/worker/invitations/{inv1_id}/accept/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Worker1 accepts cafe1 invitation
        accept_resp = worker_client.post(f'/api/cafes/worker/invitations/{inv1_id}/accept/')
        self.assertEqual(accept_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(accept_resp.data['status'], MembershipStatus.ACTIVE)

        # Worker1 can now access cafe1 resources (read-only)
        cafe_resp = worker_client.get('/api/cafes/worker/cafe/')
        self.assertEqual(cafe_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cafe_resp.data['id'], self.cafe1.id)
        self.assertEqual(worker_client.get('/api/cafes/worker/menu/').status_code, status.HTTP_200_OK)
        self.assertEqual(worker_client.get('/api/cafes/worker/seating/').status_code, status.HTTP_200_OK)
        self.assertEqual(worker_client.get('/api/cafes/worker/membership/').status_code, status.HTTP_200_OK)

        # Worker1 cannot accept second café invitation while ACTIVE
        second_accept = worker_client.post(f'/api/cafes/worker/invitations/{inv2_id}/accept/')
        self.assertEqual(second_accept.status_code, status.HTTP_400_BAD_REQUEST)

        # Worker cannot modify owner-protected resources
        self.assertEqual(
            worker_client.patch('/api/cafes/owner/cafe/', {'is_open': False}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            worker_client.post('/api/cafes/owner/menu/categories/', {'name': 'Snacks'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            worker_client.post('/api/cafes/owner/seating/', {'label': '2-Seat', 'capacity_per_set': 2, 'total_sets': 3}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Owner1 revokes worker1 -> immediate loss of access
        revoke_resp = owner1_client.post(f'/api/cafes/owner/staff/{inv1_id}/revoke/')
        self.assertEqual(revoke_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(revoke_resp.data['status'], MembershipStatus.REVOKED)
        self.assertEqual(worker_client.get('/api/cafes/worker/cafe/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(worker_client.get('/api/cafes/worker/menu/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(worker_client.get('/api/cafes/worker/seating/').status_code, status.HTTP_403_FORBIDDEN)

    # -----------------------------------------------------------------------
    # Public discovery & privacy tests
    # -----------------------------------------------------------------------

    def test_public_discovery_hides_inactive_suspended_and_unavailable_items(self):
        self.cafe2.status = CafeStatus.SUSPENDED
        self.cafe2.save()

        cafe3 = Cafe.objects.create(
            name='Inactive Cafe',
            location='Zone 4',
            owner=self.owner_unassigned,
            status=CafeStatus.INACTIVE,
        )

        active_cat = MenuCategory.objects.create(cafe=self.cafe1, name='Pastries', is_active=True)
        inactive_cat = MenuCategory.objects.create(cafe=self.cafe1, name='Hidden Cat', is_active=False)
        MenuItem.objects.create(
            cafe=self.cafe1,
            category=active_cat,
            name='Croissant',
            price=Decimal('50.00'),
            is_available=True,
        )
        MenuItem.objects.create(
            cafe=self.cafe1,
            category=active_cat,
            name='Sold Out Muffin',
            price=Decimal('40.00'),
            is_available=False,
        )
        MenuItem.objects.create(
            cafe=self.cafe1,
            category=inactive_cat,
            name='Hidden Item',
            price=Decimal('30.00'),
            is_available=True,
        )

        anon = APIClient()
        list_resp = anon.get('/api/cafes/')
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        cafe_ids = [c['id'] for c in list_resp.data]
        self.assertIn(self.cafe1.id, cafe_ids)
        self.assertNotIn(self.cafe2.id, cafe_ids)
        self.assertNotIn(cafe3.id, cafe_ids)

        # Private owner/staff info must not be leaked publicly
        first_cafe = list_resp.data[0]
        self.assertNotIn('owner', first_cafe)
        self.assertNotIn('staff_memberships', first_cafe)

        # Suspended/inactive cafés return 404 on detail & menu
        self.assertEqual(anon.get(f'/api/cafes/{self.cafe2.id}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(anon.get(f'/api/cafes/{cafe3.id}/menu/').status_code, status.HTTP_404_NOT_FOUND)

        # Public menu excludes inactive categories & unavailable items
        menu_resp = anon.get(f'/api/cafes/{self.cafe1.id}/menu/')
        self.assertEqual(menu_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(menu_resp.data), 1)
        self.assertEqual(menu_resp.data[0]['name'], 'Pastries')
        self.assertEqual([i['name'] for i in menu_resp.data[0]['items']], ['Croissant'])

    # -----------------------------------------------------------------------
    # Validation tests
    # -----------------------------------------------------------------------

    def test_cross_cafe_category_and_invalid_numeric_or_hour_validations(self):
        cat_other = MenuCategory.objects.create(cafe=self.cafe2, name='Other Cafe Cat')
        cat_own = MenuCategory.objects.create(cafe=self.cafe1, name='Own Cat')
        owner1_client = _auth_client(self.owner1)

        # Cross-cafe category rejected
        cross_item = owner1_client.post(
            '/api/cafes/owner/menu/items/',
            {'category': cat_other.id, 'name': 'Tea', 'price': '20.00'},
            format='json',
        )
        self.assertEqual(cross_item.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', cross_item.data)

        # Invalid price (<= 0) and prep_time (< 1) rejected
        for bad_price in ('0.00', '-10.00'):
            resp = owner1_client.post(
                '/api/cafes/owner/menu/items/',
                {'category': cat_own.id, 'name': 'Tea', 'price': bad_price},
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('price', resp.data)

        bad_prep = owner1_client.post(
            '/api/cafes/owner/menu/items/',
            {'category': cat_own.id, 'name': 'Tea', 'price': '15.00', 'prep_time_minutes': 0},
            format='json',
        )
        self.assertEqual(bad_prep.status_code, status.HTTP_400_BAD_REQUEST)

        # Invalid seating capacity & negative quantity rejected
        bad_cap = owner1_client.post(
            '/api/cafes/owner/seating/',
            {'label': 'Zero Seat', 'capacity_per_set': 0, 'total_sets': 2},
            format='json',
        )
        self.assertEqual(bad_cap.status_code, status.HTTP_400_BAD_REQUEST)

        bad_qty = owner1_client.post(
            '/api/cafes/owner/seating/',
            {'label': 'Negative Qty', 'capacity_per_set': 2, 'total_sets': -1},
            format='json',
        )
        self.assertEqual(bad_qty.status_code, status.HTTP_400_BAD_REQUEST)

        # Invalid operating hours (close <= open, missing times on open day) rejected
        bad_hours = owner1_client.put(
            '/api/cafes/owner/hours/',
            {'hours': [{'day_of_week': 0, 'open_time': '18:00', 'close_time': '08:00', 'is_closed': False}]},
            format='json',
        )
        self.assertEqual(bad_hours.status_code, status.HTTP_400_BAD_REQUEST)

        missing_times = owner1_client.put(
            '/api/cafes/owner/hours/',
            {'hours': [{'day_of_week': 1, 'is_closed': False}]},
            format='json',
        )
        self.assertEqual(missing_times.status_code, status.HTTP_400_BAD_REQUEST)


class CafeCSRFProtectionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email='csrf.owner@gmail.com',
            full_name='CSRF Owner',
            password='SecureP@ssword123',
            role=UserRole.CAFE_OWNER,
        )
        self.cafe = Cafe.objects.create(
            name='CSRF Test Cafe',
            location='Zone 1',
            owner=self.owner,
        )
        self.client = _auth_client(self.owner, enforce_csrf=True)

    def _csrf_token(self):
        resp = self.client.get('/api/auth/csrf/')
        return resp.data['csrfToken']

    def test_cookie_authenticated_mutation_requires_valid_csrf(self):
        # Missing CSRF token -> 403
        no_csrf = self.client.patch(
            '/api/cafes/owner/cafe/availability/',
            {'is_open': False},
            format='json',
        )
        self.assertEqual(no_csrf.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('CSRF Failed', no_csrf.data['detail'])

        # Forged CSRF token -> 403
        token = self._csrf_token()
        bad_csrf = self.client.patch(
            '/api/cafes/owner/cafe/availability/',
            {'is_open': False},
            format='json',
            HTTP_X_CSRFTOKEN='forged_token_value',
        )
        self.assertEqual(bad_csrf.status_code, status.HTTP_403_FORBIDDEN)

        # Valid CSRF token -> 200
        ok_resp = self.client.patch(
            '/api/cafes/owner/cafe/availability/',
            {'is_open': False},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        self.cafe.refresh_from_db()
        self.assertFalse(self.cafe.is_open)
