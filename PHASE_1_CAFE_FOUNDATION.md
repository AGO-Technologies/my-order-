# Campus Café Platform — Phase 1: Café Foundation

## Project Information
- **Project:** Campus Café Platform
- **Phase:** Phase 1 — Café Foundation
- **Contributor:** Gezahegn Abera
- **Implementation:** Django REST Framework backend

---

## 1. Overview

Phase 1 establishes the backend foundation for the Campus Café Platform inside the `cafes` Django application. It provides the core data models, role-based and object-level permissions, serializers, REST API endpoints, database constraints, and automated tests for:

- Café administration and registration
- Café ownership and operational controls
- Café worker invitation and membership lifecycle
- Menu categories and menu item management
- Weekly operating hours evaluated in campus local time
- Configurable seating sets
- Public café discovery

All functionality integrates with the existing `accounts.User` model, JWT cookie authentication, and CSRF enforcement without modifying `accounts`, `orders`, `students`, `transactions`, `system_admin`, `config/settings.py`, or frontend code.

---

## 2. Café Management

- **Administrator Registration:** Only authenticated users with the `ADMIN` role (`IsSystemAdmin`) can register a new café via the administrative API.
- **Single Assigned Owner:** Each café is linked to exactly one active `CAFE_OWNER` account via a `OneToOneField`, enforcing one café per owner for the MVP.
- **Administrative Lifecycle Statuses:** Every café carries an administrative `status` managed exclusively by system administrators:
  - `ACTIVE` — publicly discoverable and eligible to accept orders when open
  - `INACTIVE` — hidden from public discovery and blocked from accepting orders
  - `SUSPENDED` — hidden from public discovery and blocked from accepting orders
- **Operational Availability:** Owners independently toggle operational `is_open` status without affecting administrative `status`.
- **Service Modes:** Each café tracks `supports_dine_in` and `supports_pickup` flags to control available fulfillment modes.
- **Profile & Slug:** Each café stores `name` (unique), `slug` (unique, auto-generated if omitted), `description`, `location`, `contact_phone`, `created_at`, and `updated_at`.

---

## 3. Café Owner

Authenticated users with the existing `CAFE_OWNER` role can manage only their own assigned café (resolved directly from `request.user`, never from a client-supplied `cafe_id`):

- Retrieve and update their assigned café profile (`name`, `description`, `location`, `contact_phone`, `is_open`, `supports_dine_in`, `supports_pickup`).
- Configure and update weekly operating hours.
- Toggle operational open/closed status and dine-in/pickup service modes.
- Create, update, and delete menu categories and menu items for their café.
- Create, update, and delete seating-set configurations for their café.
- Invite existing `CAFE_WORKER` accounts by email, list staff memberships, and revoke pending or active memberships.
- Owners cannot create cafés, reassign café ownership, change administrative `status`, promote users to privileged roles, or access another café's resources.

---

## 4. Café Worker

Authenticated users with the existing `CAFE_WORKER` role participate through an explicit invitation and membership workflow:

- **Email-Based Invitation:** A café owner invites an existing active `CAFE_WORKER` user by email. Non-existent accounts or users with `CUSTOMER`, `CAFE_OWNER`, or `ADMIN` roles are rejected.
- **Worker Acceptance:** Workers view their pending invitations and must explicitly accept an invitation before their membership becomes `ACTIVE`.
- **Membership Lifecycle:** `CafeStaffMembership.status` tracks `PENDING`, `ACTIVE`, and `REVOKED`.
- **Single Active Assignment:** A database partial unique constraint ensures a worker can hold at most one `ACTIVE` café assignment at a time.
- **Immediate Revocation:** When an owner revokes a `PENDING` or `ACTIVE` membership, the worker immediately loses access to assigned café endpoints.
- **Read-Only Scope:** Active workers can view their membership, assigned café details, active menu, and seating configurations, and cannot modify café settings, prices, categories, seating, or other workers.

---

## 5. Menu Management

Menu management is structured around two models scoped strictly to a café:

- **`MenuCategory`:** Belongs to a `Cafe`, with `name` (unique per café), `display_order`, `is_active`, and timestamps.
- **`MenuItem`:** Belongs to a `Cafe` and `MenuCategory`, with `name` (unique per café and category), `description`, `price` (`DecimalField(max_digits=10, decimal_places=2)`), `prep_time_minutes`, `is_available`, and timestamps.
- **Validation & Controls:**
  - `price` must be greater than `0.00` (enforced in serializers, `clean()`, and DB check constraints).
  - `prep_time_minutes` must be at least `1`.
  - `MenuItem.category` must belong to the same `Cafe` as the item; cross-café category assignment is rejected.
  - Only the owning `CAFE_OWNER` can create, edit, or remove categories and items.
  - Public endpoints return only `is_active=True` categories and `is_available=True` items belonging to `ACTIVE` cafés.
  - Image uploads are omitted because media storage and `Pillow` are not configured in this phase.

---

## 6. Operating Hours

- **`CafeOperatingHour`:** Stores one record per café per weekday (`day_of_week` `0`–`6` for Monday–Sunday), `open_time`, `close_time`, and `is_closed`.
- **Campus Timezone Interpretation:** `Cafe.is_within_operating_hours()` and `Cafe.is_currently_open()` convert timestamps to `Africa/Addis_Ababa` using Python `zoneinfo` without modifying `TIME_ZONE` in `config/settings.py`.
- **Validation & Safety:**
  - Open days require both `open_time` and `close_time` with `open_time < close_time`.
  - Closed days (`is_closed=True`) clear opening/closing times and evaluate as closed.
  - Bulk weekly updates run inside `transaction.atomic()` and reject duplicate weekday entries.

---

## 7. Seating Configuration

- **`SeatingSet`:** Models configurable table/chair set types per café rather than permanently numbered physical tables.
- **Fields:** `cafe`, `label` (unique per café, e.g., `2-Seat Set`, `4-Seat Set`, `6-Seat Set`), `capacity_per_set` (`>= 1`), `total_sets` (`>= 0`), `is_active`, and timestamps.
- **Computed Total Capacity:** `total_capacity` is derived dynamically (`capacity_per_set * total_sets` when active, `0` when inactive) with no separate manually editable availability counter that could drift out of sync.
- **Deferred Scope:** Seating reservations and live allocation during ordering are intentionally deferred to the future orders/seating integration phase.

---

## 8. Public Café Discovery

Public discovery endpoints use `AllowAny` permissions and enforce strict visibility and privacy rules:

- Only cafés with `status='ACTIVE'` appear in `GET /api/cafes/` or resolve on detail/menu/hours/seating routes; `INACTIVE` and `SUSPENDED` cafés return `404 Not Found`.
- Public menu responses include only `is_active=True` categories and `is_available=True` items.
- Public responses expose only public café profile, operating hours, service availability (`can_accept_orders`, `supports_dine_in`, `supports_pickup`), menu items, and seating configurations—never owner emails/IDs, staff lists, or internal administrative metadata.

---

## 9. API Overview

All endpoints are mounted under `/api/cafes/` via `backend/config/urls.py` → `backend/cafes/urls.py`:

- **Administrator (`/api/cafes/admin/...` — `IsSystemAdmin`):**
  - `GET`, `POST` `/api/cafes/admin/cafes/` — list all cafés or register a café with an existing `CAFE_OWNER`
  - `GET`, `PATCH` `/api/cafes/admin/cafes/<id>/` — inspect or update café details
  - `PATCH` `/api/cafes/admin/cafes/<id>/status/` — update administrative `status` (`ACTIVE`, `INACTIVE`, `SUSPENDED`)
  - `PATCH` `/api/cafes/admin/cafes/<id>/owner/` — safely reassign café ownership
- **Owner (`/api/cafes/owner/...` — `IsAssignedCafeOwner`):**
  - `GET`, `PATCH` `/api/cafes/owner/cafe/` — view or update own café profile
  - `PATCH` `/api/cafes/owner/cafe/availability/` — toggle `is_open`, `supports_dine_in`, `supports_pickup`
  - `GET`, `PUT` `/api/cafes/owner/hours/` and `PATCH` `/api/cafes/owner/hours/<day_of_week>/` — manage weekly operating hours
  - `GET`, `POST` `/api/cafes/owner/menu/categories/` and `GET`, `PATCH`, `DELETE` `/api/cafes/owner/menu/categories/<id>/`
  - `GET`, `POST` `/api/cafes/owner/menu/items/` and `GET`, `PATCH`, `DELETE` `/api/cafes/owner/menu/items/<id>/`
  - `GET`, `POST` `/api/cafes/owner/seating/` and `GET`, `PATCH`, `DELETE` `/api/cafes/owner/seating/<id>/`
  - `GET` `/api/cafes/owner/staff/`, `POST` `/api/cafes/owner/staff/invite/`, `POST` `/api/cafes/owner/staff/<id>/revoke/`
- **Worker (`/api/cafes/worker/...` — `IsCafeWorker` / `HasActiveCafeMembership`):**
  - `GET` `/api/cafes/worker/invitations/` and `POST` `/api/cafes/worker/invitations/<id>/accept/`
  - `GET` `/api/cafes/worker/membership/`, `/api/cafes/worker/cafe/`, `/api/cafes/worker/menu/`, `/api/cafes/worker/seating/`
- **Public Discovery (`/api/cafes/...` — `AllowAny`):**
  - `GET` `/api/cafes/`
  - `GET` `/api/cafes/<id>/`, `/api/cafes/<id>/menu/`, `/api/cafes/<id>/hours/`, `/api/cafes/<id>/seating/` (and corresponding `<slug>` routes)

---

## 10. Database Models

All six models live in `backend/cafes/models.py` and reference `settings.AUTH_USER_MODEL`:

1. **`Cafe`** — Core café entity with a `OneToOneField` (`PROTECT`) to `User` (`owner`), lifecycle status, operational availability, and service toggles.
2. **`CafeOperatingHour`** — `ForeignKey` (`CASCADE`) to `Cafe` storing one schedule entry per weekday (`day_of_week` `0`–`6`).
3. **`CafeStaffMembership`** — `ForeignKey` (`CASCADE`) to `Cafe`, `ForeignKey` (`CASCADE`) to `User` (`worker`), and `ForeignKey` (`SET_NULL`) to `User` (`invited_by`), managing `PENDING` / `ACTIVE` / `REVOKED` assignments.
4. **`MenuCategory`** — `ForeignKey` (`CASCADE`) to `Cafe` grouping menu items by ordered category.
5. **`MenuItem`** — `ForeignKey` (`CASCADE`) to `Cafe` and `ForeignKey` (`CASCADE`) to `MenuCategory` storing pricing, preparation time, and availability.
6. **`SeatingSet`** — `ForeignKey` (`CASCADE`) to `Cafe` defining capacity-based seating sets and quantities.

---

## 11. Security

- **Authentication Reuse:** Inherits `JWTCookieAuthentication`, `IsAuthenticated` defaults, and `accounts.permissions` (`IsSystemAdmin`, `IsCafeOwner`, `IsCafeWorker`) without duplicating auth logic.
- **Role-Based & Object-Level Isolation:** `IsAssignedCafeOwner` and `HasActiveCafeMembership` resolve café scope from the authenticated user and enforce `obj.cafe_id` ownership checks to prevent BOLA/IDOR and cross-café access.
- **Ownership & Staff Validation:** Only active `CAFE_OWNER` users can own a café, and only active `CAFE_WORKER` users can be invited. Owners cannot promote users or reassign ownership.
- **Protected Fields & Mass Assignment Defense:** `OwnerCafeUpdateSerializer` and `OwnerAvailabilitySerializer` exclude and explicitly reject modifications to `owner`, `owner_id`, `owner_email`, `status`, and `slug`.
- **Database Constraints:** Enforced at schema level for single café per owner (`OneToOneField`), single active café per worker (partial `UniqueConstraint`), unique operating days, unique category/item/seating names per café, positive prices (`> 0`), positive prep times (`>= 1`), positive seating capacities (`>= 1`), and non-negative set counts (`>= 0`).
- **CSRF Preservation:** Cookie-authenticated mutations continue to enforce `X-CSRFToken` verification via `JWTCookieAuthentication`.

---

## 12. Testing and Verification

Verified against the implemented codebase:

- **55 backend tests passed** (`python manage.py test`):
  - **41 existing `accounts` tests** passed (`AuthenticationAndSecurityTests` and `CSRFProtectionTests`)
  - **14 `cafes` foundation tests** passed (`CafeFoundationTests` and `CafeCSRFProtectionTests`)
- **Django system check (`python manage.py check`):** `0` issues (`System check identified no issues (0 silenced).`)
- **Database migration:** `cafes.0001_initial` generated and applied successfully (`Applying cafes.0001_initial... OK`)
- **Migration parity check (`python manage.py makemigrations --check --dry-run`):** `No changes detected`

---

## 13. Scope and Future Work

The following items are intentionally outside Phase 1 and are not implemented in this phase:

- Owner and worker frontend dashboards
- Student ordering workflows
- Order processing and order status tracking
- Actual seating reservations and allocation
- Payment gateway integration
- Menu item image uploads

---

## 14. Contributor

**Implemented by: Gezahegn Abera**

Campus Café Platform — Phase 1 Café Foundation.
