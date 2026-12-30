# API reference - Batch 1 (authentication, users, farms, blocks)

Authentication, user management, farms and blocks.

Base URL: `/api/v1`. Send `Authorization: Bearer <access_token>` on every endpoint except those marked Public. Every response uses the envelope `{"success", "message", "data"[, "meta"]}` or, on failure, `{"success": false, "message", "errors": []}`.

Status codes: 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate, wrong state) - 422 validation / business rule - 429 rate limited - 500 server error.

All examples below are **real responses** captured from the running API.

List endpoints accept `page`, `per_page` (max 100), `sort_by`, `sort_dir` and return `meta: {page, per_page, total, total_pages}`.

## Endpoint summary

| Method | URL | Who | Purpose |
|---|---|---|---|
| POST | `/api/v1/auth/login` | Public (rate limited) | Sign in with username or e-mail |
| GET | `/api/v1/auth/profile` | Any signed-in user | Current user, system permissions and the farms they can access |
| PUT | `/api/v1/auth/profile` | Any signed-in user | Change own full_name, phone_number or email |
| POST | `/api/v1/users` | OWNER | Create an account |
| GET | `/api/v1/users` | OWNER | Users the owner manages |
| GET | `/api/v1/users/{admin_id}` | OWNER | One user with their farm assignments |
| PUT | `/api/v1/users/{admin_id}` | OWNER | Edit full_name, email or phone_number |
| PATCH | `/api/v1/users/{admin_id}/status` | OWNER | ACTIVE, INACTIVE or SUSPENDED |
| PUT | `/api/v1/users/{admin_id}/role` | OWNER | Switch between ADMIN and AGRONOMIST; farm roles are kept in sync |
| POST | `/api/v1/users/{agro_id}/reset-password` | OWNER | Generates a new temporary password (shown once), signs the user out everywhere and forces a change at next login |
| PUT | `/api/v1/auth/change-password` | Any signed-in user | Policy: 8+ chars, upper, lower, digit, no username/e-mail name |
| POST | `/api/v1/farms` | OWNER | Creates the farm (caller becomes owner), a unique farm_code and the farm's primary weather location from the GPS point |
| GET | `/api/v1/farms` | OWNER, ADMIN, AGRONOMIST | Only farms the caller owns or is assigned to |
| GET | `/api/v1/farms/{farm_id}` | Anyone with access to the farm | Farm details with summary counts (blocks, block acreage, active cycles, users) |
| PUT | `/api/v1/farms/{farm_id}` | OWNER | Updates farm fields |
| POST | `/api/v1/farms/{farm_id}/users` | OWNER | The user's role on the farm is their system role |
| GET | `/api/v1/farms/{farm_id}/users` | OWNER | Users assigned to the farm (filter ?status=ACTIVE|REVOKED) |
| POST | `/api/v1/blocks` | OWNER | Block code (B01, B02 ...) is generated if omitted |
| GET | `/api/v1/blocks` | OWNER, ADMIN, AGRONOMIST (assigned farms only) | Shows open cycles and current crops per block |
| GET | `/api/v1/blocks/{block_id}` | Anyone with access to the farm | Block details with its production-cycle history |
| PUT | `/api/v1/blocks/{block_id}` | OWNER | farm_id cannot be changed |
| DELETE | `/api/v1/blocks/{block2_id}` | OWNER | Soft delete; refused while the block has planned/active/harvesting cycles |
| POST | `/api/v1/auth/refresh` | Public (rate limited) | Rotates the pair; the old refresh token stops working (re-using it revokes the whole session family) |
| POST | `/api/v1/auth/forgot-password` | Public (rate limited) | Always answers 200 (does not reveal whether the e-mail exists) |
| POST | `/api/v1/auth/reset-password` | Public (rate limited) | Single-use token, valid 60 minutes |
| POST | `/api/v1/auth/logout` | Any signed-in user | Revokes the access token and the refresh token |

## 1. Authentication

### Login as owner

`POST /api/v1/auth/login`

**Who:** Public (rate limited)  
**Purpose:** Sign in with username or e-mail. Returns an access token (30 min) and a refresh token (7 days).

**Request body**
```json
{
  "identifier": "jane",
  "password": "Str0ng!Passw0rd"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Login successful",
  "data": {
    "access_token": "<jwt>",
    "refresh_token": "<jwt>",
    "token_type": "Bearer",
    "expires_in": 1800,
    "user": {
      "user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
      "full_name": "Jane Farmer",
      "username": "jane",
      "email": "jane@example.com",
      "phone_number": null,
      "role": "OWNER",
      "must_change_password": false
    }
  }
}
```

### Get profile

`GET /api/v1/auth/profile`

**Who:** Any signed-in user  
**Purpose:** Current user, system permissions and the farms they can access.

**Response 200**
```json
{
  "success": true,
  "message": "Profile retrieved",
  "data": {
    "user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "full_name": "Jane Farmer",
    "username": "jane",
    "email": "jane@example.com",
    "phone_number": null,
    "role": "OWNER",
    "must_change_password": false,
    "profile_photo": null,
    "last_login": "2026-12-23T00:19:22",
    "account_status": "ACTIVE",
    "permissions": [
      "advisory.manage",
      "audit.view",
      "..."
    ],
    "farms": []
  }
}
```

### Update profile

`PUT /api/v1/auth/profile`

**Who:** Any signed-in user  
**Purpose:** Change own full_name, phone_number or email. Role/username/status cannot be changed here.

**Request body**
```json
{
  "phone_number": "+254712345678"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Profile updated",
  "data": {
    "user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "full_name": "Jane Farmer",
    "username": "jane",
    "email": "jane@example.com",
    "phone_number": "+254712345678",
    "role": "OWNER",
    "must_change_password": false
  }
}
```

## 2. User management (OWNER)

### Create admin

`POST /api/v1/users`

**Who:** OWNER  
**Purpose:** Create an account. A temporary password is generated and shown once; the user must change it at first login.

**Request body**
```json
{
  "full_name": "Adam Admin",
  "username": "adam",
  "email": "adam@example.com",
  "phone_number": "+254700000001",
  "role": "ADMIN"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "User created successfully",
  "data": {
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "full_name": "Adam Admin",
    "username": "adam",
    "email": "adam@example.com",
    "phone_number": "+254700000001",
    "profile_photo": null,
    "role": "ADMIN",
    "account_status": "ACTIVE",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22",
    "farm_ids": [],
    "temporary_password": "MVJ363GZj&#Tz$",
    "temporary_password_note": "Shown once. Share it securely; the user must change it at first login."
  }
}
```

### Create agronomist

`POST /api/v1/users`

**Who:** OWNER  
**Purpose:** Same endpoint, role AGRONOMIST. Optional `farm_ids` assigns farms immediately; optional `temporary_password` sets a chosen initial password.

**Request body**
```json
{
  "full_name": "Agnes Agronomist",
  "username": "agnes",
  "email": "agnes@example.com",
  "role": "AGRONOMIST"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "User created successfully",
  "data": {
    "user_id": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "full_name": "Agnes Agronomist",
    "username": "agnes",
    "email": "agnes@example.com",
    "phone_number": null,
    "profile_photo": null,
    "role": "AGRONOMIST",
    "account_status": "ACTIVE",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22",
    "farm_ids": [],
    "temporary_password": "rwliUtl7GHoBU%",
    "temporary_password_note": "Shown once. Share it securely; the user must change it at first login."
  }
}
```

### List users

`GET /api/v1/users?role=ADMIN&per_page=10`

**Who:** OWNER  
**Purpose:** Users the owner manages. Filters: role, status, farm_id, q; sorting: sort_by (full_name, username, created_at, last_login, status), sort_dir; paging: page, per_page.

**Response 200**
```json
{
  "success": true,
  "message": "Users retrieved",
  "data": [
    {
      "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
      "full_name": "Adam Admin",
      "username": "adam",
      "email": "adam@example.com",
      "phone_number": "+254700000001",
      "role": "ADMIN",
      "account_status": "ACTIVE",
      "last_login": null,
      "created_at": "2026-12-23T00:19:22",
      "farms_count": 0
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 10,
    "total": 1,
    "total_pages": 1
  }
}
```

### Get user

`GET /api/v1/users/{admin_id}`

**Who:** OWNER  
**Purpose:** One user with their farm assignments.

**Response 200**
```json
{
  "success": true,
  "message": "User retrieved",
  "data": {
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "full_name": "Adam Admin",
    "username": "adam",
    "email": "adam@example.com",
    "phone_number": "+254700000001",
    "profile_photo": null,
    "role": "ADMIN",
    "account_status": "ACTIVE",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22",
    "farms": []
  }
}
```

### Update user

`PUT /api/v1/users/{admin_id}`

**Who:** OWNER  
**Purpose:** Edit full_name, email or phone_number.

**Request body**
```json
{
  "full_name": "Adam K. Admin"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "User updated",
  "data": {
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "full_name": "Adam K. Admin",
    "username": "adam",
    "email": "adam@example.com",
    "phone_number": "+254700000001",
    "profile_photo": null,
    "role": "ADMIN",
    "account_status": "ACTIVE",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22"
  }
}
```

### Change user status

`PATCH /api/v1/users/{admin_id}/status`

**Who:** OWNER  
**Purpose:** ACTIVE, INACTIVE or SUSPENDED. Takes effect immediately; existing sessions stop working.

**Request body**
```json
{
  "status": "SUSPENDED",
  "reason": "Leave of absence"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "User status set to SUSPENDED",
  "data": {
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "full_name": "Adam K. Admin",
    "username": "adam",
    "email": "adam@example.com",
    "phone_number": "+254700000001",
    "profile_photo": null,
    "role": "ADMIN",
    "account_status": "SUSPENDED",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22"
  }
}
```

### Change user role

`PUT /api/v1/users/{admin_id}/role`

**Who:** OWNER  
**Purpose:** Switch between ADMIN and AGRONOMIST; farm roles are kept in sync.

**Request body**
```json
{
  "role": "ADMIN"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "User role updated",
  "data": {
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "full_name": "Adam K. Admin",
    "username": "adam",
    "email": "adam@example.com",
    "phone_number": "+254700000001",
    "profile_photo": null,
    "role": "ADMIN",
    "account_status": "ACTIVE",
    "must_change_password": true,
    "last_login": null,
    "created_at": "2026-12-23T00:19:22"
  }
}
```

### Reset user password

`POST /api/v1/users/{agro_id}/reset-password`

**Who:** OWNER  
**Purpose:** Generates a new temporary password (shown once), signs the user out everywhere and forces a change at next login.

**Response 200**
```json
{
  "success": true,
  "message": "Password reset",
  "data": {
    "user_id": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "temporary_password": "b*5e8XPhhq?Ert",
    "temporary_password_note": "Shown once. The user must change it at next login."
  }
}
```

## 3. First login of new users

### Admin first login

`POST /api/v1/auth/login`

**Who:** Public  
**Purpose:** Works, but only profile, change-password and logout are allowed until the password is changed (`must_change_password: true`).

**Request body**
```json
{
  "identifier": "adam",
  "password": "{{admin_temp}}"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Login successful",
  "data": {
    "access_token": "<jwt>",
    "refresh_token": "<jwt>",
    "token_type": "Bearer",
    "expires_in": 1800,
    "user": {
      "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
      "full_name": "Adam K. Admin",
      "username": "adam",
      "email": "adam@example.com",
      "phone_number": "+254700000001",
      "role": "ADMIN",
      "must_change_password": true
    }
  }
}
```

### Admin changes password

`PUT /api/v1/auth/change-password`

**Who:** Any signed-in user  
**Purpose:** Policy: 8+ chars, upper, lower, digit, no username/e-mail name. Revokes all other sessions and returns a fresh token pair.

**Request body**
```json
{
  "current_password": "{{admin_temp}}",
  "new_password": "Adm1n!Secure#2026"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Password changed successfully",
  "data": {
    "access_token": "<jwt>",
    "refresh_token": "<jwt>",
    "token_type": "Bearer",
    "expires_in": 1800
  }
}
```

## 4. Farms

### Create farm

`POST /api/v1/farms`

**Who:** OWNER  
**Purpose:** Creates the farm (caller becomes owner), a unique farm_code and the farm's primary weather location from the GPS point. `county` takes the official county name (or send `county_id`).

**Request body**
```json
{
  "farm_name": "Kinangop Highlands Farm",
  "county": "Nyandarua",
  "sub_county": "Kinangop",
  "ward": "Engineer",
  "physical_location": "Off Njabini-Naivasha road",
  "latitude": -0.6667,
  "longitude": 36.6,
  "altitude_m": 2400,
  "total_acreage": 120,
  "description": "Potato, cabbage and maize farm"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Farm created successfully",
  "data": {
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "farm_code": "FRM-C8OKR5",
    "owner_user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "county_id": 18,
    "county": "Nyandarua",
    "sub_county": "Kinangop",
    "ward": "Engineer",
    "physical_location": "Off Njabini-Naivasha road",
    "latitude": -0.6667,
    "longitude": 36.6,
    "altitude_m": 2400,
    "total_acreage": 120.0,
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "description": "Potato, cabbage and maize farm",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:23",
    "my_role": "OWNER",
    "summary": {
      "blocks_count": 0,
      "blocks_acreage": 0.0,
      "active_cycles": 0,
      "users_count": 0
    }
  }
}
```

### List farms

`GET /api/v1/farms?q=Kinangop`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Only farms the caller owns or is assigned to. Filters: status, county_id, q; sort_by farm_name|created_at|total_acreage|county.

**Response 200**
```json
{
  "success": true,
  "message": "Farms retrieved",
  "data": [
    {
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "farm_code": "FRM-C8OKR5",
      "county_id": 18,
      "county": "Nyandarua",
      "sub_county": "Kinangop",
      "latitude": -0.6667,
      "longitude": 36.6,
      "total_acreage": 120.0,
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:23",
      "blocks_count": 0,
      "active_cycles": 0,
      "my_role": "OWNER"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

### Get farm

`GET /api/v1/farms/{farm_id}`

**Who:** Anyone with access to the farm  
**Purpose:** Farm details with summary counts (blocks, block acreage, active cycles, users).

**Response 200**
```json
{
  "success": true,
  "message": "Farm retrieved",
  "data": {
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "farm_code": "FRM-C8OKR5",
    "owner_user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "county_id": 18,
    "county": "Nyandarua",
    "sub_county": "Kinangop",
    "ward": "Engineer",
    "physical_location": "Off Njabini-Naivasha road",
    "latitude": -0.6667,
    "longitude": 36.6,
    "altitude_m": 2400,
    "total_acreage": 120.0,
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "description": "Potato, cabbage and maize farm",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:23",
    "my_role": "OWNER",
    "summary": {
      "blocks_count": 0,
      "blocks_acreage": 0.0,
      "active_cycles": 0,
      "users_count": 0
    }
  }
}
```

### Update farm

`PUT /api/v1/farms/{farm_id}`

**Who:** OWNER  
**Purpose:** Updates farm fields. Ownership cannot be changed; total acreage cannot fall below the acreage already allocated to blocks.

**Request body**
```json
{
  "description": "Potato, cabbage, maize and beans",
  "total_acreage": 125
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Farm updated",
  "data": {
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "farm_code": "FRM-C8OKR5",
    "owner_user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "county_id": 18,
    "county": "Nyandarua",
    "sub_county": "Kinangop",
    "ward": "Engineer",
    "physical_location": "Off Njabini-Naivasha road",
    "latitude": -0.6667,
    "longitude": 36.6,
    "altitude_m": 2400,
    "total_acreage": 125.0,
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "description": "Potato, cabbage, maize and beans",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:23",
    "my_role": "OWNER",
    "summary": {
      "blocks_count": 0,
      "blocks_acreage": 0.0,
      "active_cycles": 0,
      "users_count": 0
    }
  }
}
```

### Assign admin to farm

`POST /api/v1/farms/{farm_id}/users`

**Who:** OWNER  
**Purpose:** The user's role on the farm is their system role. A revoked assignment is re-activated.

**Request body**
```json
{
  "user_id": "{{admin_id}}"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "User assigned to farm",
  "data": {
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
    "role": "ADMIN",
    "status": "ACTIVE"
  }
}
```

### List farm users

`GET /api/v1/farms/{farm_id}/users`

**Who:** OWNER  
**Purpose:** Users assigned to the farm (filter ?status=ACTIVE|REVOKED).

**Response 200**
```json
{
  "success": true,
  "message": "Farm users retrieved",
  "data": [
    {
      "user_id": "a680db8b-2864-40d1-b076-daed4295d515",
      "full_name": "Adam K. Admin",
      "username": "adam",
      "email": "adam@example.com",
      "phone_number": "+254700000001",
      "role": "ADMIN",
      "account_status": "ACTIVE",
      "assignment_status": "ACTIVE",
      "assigned_at": "2026-12-23T00:19:23",
      "revoked_at": null
    },
    {
      "user_id": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "full_name": "Agnes Agronomist",
      "username": "agnes",
      "email": "agnes@example.com",
      "phone_number": null,
      "role": "AGRONOMIST",
      "account_status": "ACTIVE",
      "assignment_status": "ACTIVE",
      "assigned_at": "2026-12-23T00:19:23",
      "revoked_at": null
    }
  ]
}
```

## 5. Farm blocks

### Create block

`POST /api/v1/blocks`

**Who:** OWNER  
**Purpose:** Block code (B01, B02 ...) is generated if omitted. The sum of block acreage cannot exceed the farm's total acreage.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_name": "North Field",
  "acreage": 40,
  "soil_type": "Volcanic loam",
  "irrigation_type": "DRIP"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Block created successfully",
  "data": {
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_name": "North Field",
    "block_code": "B01",
    "acreage": 40.0,
    "soil_type": "Volcanic loam",
    "irrigation_type": "DRIP",
    "latitude": null,
    "longitude": null,
    "description": null,
    "status": "ACTIVE",
    "created_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "created_at": "2026-12-23T00:19:23",
    "updated_at": "2026-12-23T00:19:23",
    "deleted_at": null,
    "farm_name": "Kinangop Highlands Farm"
  }
}
```

### List blocks

`GET /api/v1/blocks?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (assigned farms only)  
**Purpose:** Shows open cycles and current crops per block. Filters: farm_id, status, irrigation_type, q; sort_by block_name|block_code|acreage|created_at|farm_name.

**Response 200**
```json
{
  "success": true,
  "message": "Blocks retrieved",
  "data": [
    {
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_name": "North Field",
      "block_code": "B01",
      "acreage": 40.0,
      "soil_type": "Volcanic loam",
      "irrigation_type": "DRIP",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:23",
      "open_cycles": 0,
      "current_crops": null
    },
    {
      "block_id": "d9aa3c42-6713-4496-9e58-8fd41a8f976b",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_name": "South Field",
      "block_code": "S1",
      "acreage": 30.0,
      "soil_type": null,
      "irrigation_type": "RAIN_FED",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:23",
      "open_cycles": 0,
      "current_crops": null
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1
  }
}
```

### Get block

`GET /api/v1/blocks/{block_id}`

**Who:** Anyone with access to the farm  
**Purpose:** Block details with its production-cycle history.

**Response 200**
```json
{
  "success": true,
  "message": "Block retrieved",
  "data": {
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_name": "North Field",
    "block_code": "B01",
    "acreage": 40.0,
    "soil_type": "Volcanic loam",
    "irrigation_type": "DRIP",
    "latitude": null,
    "longitude": null,
    "description": null,
    "status": "ACTIVE",
    "created_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "created_at": "2026-12-23T00:19:23",
    "updated_at": "2026-12-23T00:19:23",
    "deleted_at": null,
    "farm_name": "Kinangop Highlands Farm",
    "cycles": []
  }
}
```

### Update block

`PUT /api/v1/blocks/{block_id}`

**Who:** OWNER  
**Purpose:** farm_id cannot be changed. Acreage cannot fall below the acreage of open cycles.

**Request body**
```json
{
  "soil_type": "Deep volcanic loam",
  "status": "ACTIVE"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Block updated",
  "data": {
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_name": "North Field",
    "block_code": "B01",
    "acreage": 40.0,
    "soil_type": "Deep volcanic loam",
    "irrigation_type": "DRIP",
    "latitude": null,
    "longitude": null,
    "description": null,
    "status": "ACTIVE",
    "created_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "created_at": "2026-12-23T00:19:23",
    "updated_at": "2026-12-23T00:19:23",
    "deleted_at": null,
    "farm_name": "Kinangop Highlands Farm"
  }
}
```

### Delete block

`DELETE /api/v1/blocks/{block2_id}`

**Who:** OWNER  
**Purpose:** Soft delete; refused while the block has planned/active/harvesting cycles. History is kept.

**Response 200**
```json
{
  "success": true,
  "message": "Block deleted. Historical records are preserved",
  "data": null
}
```

## 6. Access-control checks (these must be refused)

### Admin tries to create a user

`POST /api/v1/users`

**Who:** ADMIN (403)  
**Purpose:** Only the owner can create users.

**Request body**
```json
{
  "full_name": "X Y",
  "username": "xy",
  "email": "xy@example.com",
  "role": "ADMIN"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "You do not have permission to perform this action",
  "errors": []
}
```

### Agronomist tries to create a farm

`POST /api/v1/farms`

**Who:** AGRONOMIST (403)  
**Purpose:** Only the owner can create farms.

**Request body**
```json
{
  "farm_name": "Nope"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "You do not have permission to perform this action",
  "errors": []
}
```

### Admin tries to create a block

`POST /api/v1/blocks`

**Who:** ADMIN (403)  
**Purpose:** Block management is an owner permission.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_name": "Nope",
  "acreage": 1
}
```

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

### Invalid block (validation)

`POST /api/v1/blocks`

**Who:** OWNER (422)  
**Purpose:** Acreage above the farm's remaining capacity.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_name": "Too big",
  "acreage": 500
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "acreage",
      "message": "Farm total is 125.00 acres and other blocks already use 40.00; only 85.00 acres remain"
    }
  ]
}
```

## 7. Refresh and logout

### Refresh token

`POST /api/v1/auth/refresh`

**Who:** Public (rate limited)  
**Purpose:** Rotates the pair; the old refresh token stops working (re-using it revokes the whole session family).

**Request body**
```json
{
  "refresh_token": "{{owner_refresh}}"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Token refreshed",
  "data": {
    "access_token": "<jwt>",
    "refresh_token": "<jwt>",
    "token_type": "Bearer",
    "expires_in": 1800
  }
}
```

### Forgot password

`POST /api/v1/auth/forgot-password`

**Who:** Public (rate limited)  
**Purpose:** Always answers 200 (does not reveal whether the e-mail exists). A reset link is e-mailed when MAIL_HOST is configured.

**Request body**
```json
{
  "email": "adam@example.com"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "If that e-mail belongs to an active account, a reset link has been sent",
  "data": null
}
```

### Reset password

`POST /api/v1/auth/reset-password`

**Who:** Public (rate limited)  
**Purpose:** Single-use token, valid 60 minutes. Revokes all sessions. (Shown with a placeholder token: it cannot be called without the e-mailed token.)

**Request body**
```json
{
  "token": "<token from the e-mail>",
  "new_password": "N3w!Secure#Pass"
}
```

**Response 400**
```json
{
  "success": false,
  "message": "Invalid or expired reset token",
  "errors": []
}
```

### Logout

`POST /api/v1/auth/logout`

**Who:** Any signed-in user  
**Purpose:** Revokes the access token and the refresh token.

**Request body**
```json
{
  "refresh_token": "{{owner_refresh}}"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Logged out successfully",
  "data": null
}
```

