# Angaba Credit Partner API

Connect your own app, website or core system to your Angaba Credit workspace. You can register clients, submit loan applications, post repayments, and receive webhooks when anything changes.

Approving and disbursing loans stays with your staff inside Angaba Credit. The API can't send money out.

## Getting access

1. API access is included in the **Professional** and **Enterprise** plans. It isn't available on Starter or during a free trial.
2. A business admin opens **Integrations → Developers → API & Webhooks** and creates a key. Pick only the access the system needs.
3. Copy the key when it's shown. It is displayed once and can't be recovered. If you lose it, revoke it and create a new one.

**Keep the key on your server.** Never put it in your website's HTML or JavaScript, or in a mobile app: anyone could copy it from there. Your website's form posts to your own server, and your server calls Angaba Credit. See "Using it from your website" below.

## Authentication

Every call needs two headers:

```
X-Tenant: <your workspace code, shown on the API & Webhooks page>
Authorization: Api-Key lp_live_xxxxxxxx_...
```

(`X-Api-Key: <key>` also works in place of `Authorization`.)

Base URL: `https://api.angabalokolumcredit.com/api/v1/partner/`. Bodies are JSON.

A key stops working if:
- an admin revokes it,
- it reaches its expiry date,
- the admin who created it is deactivated or is no longer an admin, or
- it's used from an IP address outside its allowlist (if you set one).

| Status | Meaning |
|---|---|
| 401 | Missing, wrong, revoked or expired key, or a blocked IP |
| 403 | The key lacks the scope for this call, or API access is off for the organisation |
| 409 | Duplicate (same `external_ref`, or a repayment `reference` already recorded) |
| 429 | Over the key's requests-per-minute limit. Wait and retry |

### Scopes

| Scope | Allows |
|---|---|
| `members:read` / `members:write` | Look up clients / register and update clients |
| `loans:read` / `loans:write` | View loans, schedules and products / submit applications |
| `repayments:read` / `repayments:write` | View / post repayments |
| `sms:send` | Send an SMS through your SMS setup (e.g. sign-in codes) |

## Endpoints

### Check your key
`GET /ping/` → `{ "ok": true, "tenant": "...", "key": { "name", "prefix", "scopes" } }`

### Clients
- `GET /members/?phone=0712345678` (also `?id_number=` or `?external_ref=`). Paginated: `{ count, next, previous, results }`; `?page_size=` up to 100.
- `GET /members/{id}/`
- `POST /members/`

  ```json
  { "first_name": "Peter", "last_name": "Otieno", "phone_number": "0711222333",
    "id_number": "30111222", "email": "peter@example.com",
    "credit_score": 70, "loan_limit": "20000", "external_ref": "YOUR-ID-42" }
  ```

  `external_ref` is your own ID for the client. Use it to find them later.

  The same call takes the rest of the onboarding form: `middle_name`, `date_of_birth`, `gender`, `kra_pin_number`, `business_name`, `city`, `town`, `landmark`, `address`, `county`, map coordinates (`home_latitude`/`home_longitude`, `business_latitude`/`business_longitude`), `employment` (`{ "employment_type", "employer_name", "monthly_income" }`), `next_of_kin` (a list of `{ "full_name", "relationship", "phone_number", "address", "is_primary" }`) and `guarantors`. New clients wait for your staff to activate them (`member.activated` webhook).
- `PATCH /members/{id}/`. Accepts `external_ref`, `id_number`, `credit_score`, `loan_limit`, `city`, `town`, `landmark`, `address`, `county`, `business_name`, `alt_phone`. Name and phone changes go through Angaba Credit's verified contact-change process.
- `POST /members/{id}/activate/` activates a client so loans can be created for them. It never sends the client an SMS or email. A `member.activated` webhook follows.

  ```json
  { "kyc_verified": true, "registration_fee_paid": true }
  ```

  Activation follows your organisation's settings, and a check you've switched off never blocks:
  - `kyc_verified: true` confirms you've checked the client's ID. You only need it when **KYC Before Activation** is on (Settings → Clients) and the client isn't verified yet.
  - `registration_fee_paid: true` confirms the client has paid the registration fee. You only need it when the registration fee is switched on with an amount above 0 (Settings → Financial).
  - Clients must still have the details your organisation marks as required.

  A refusal returns `400` with a `code` (`KYC_NOT_VERIFIED`, `REGISTRATION_FEE_UNPAID`, `REQUIRED_DETAILS_MISSING` or `DO_NOT_LEND`), a readable `detail`, and `blockers`, which lists every reason. Nothing is saved from a refused call. Activating a client who is already active returns the client unchanged.

### Loan products
`GET /products/` lists active products with their limits. Use the `id` when applying.

A product with `daily_interest: true` charges interest only for the days the client keeps the money (`interest_rate` per `interest_rate_period`, counted by the day), never fewer than `min_interest_days`. Its schedule shows the full term; repaying early costs less.

### Loans
- `GET /loans/?member_id=&status=&external_ref=`
- `GET /loans/{id}/` returns the loan and its repayment schedule.
- `GET /loans/{id}/payoff/?date=YYYY-MM-DD` (default today) returns what clears the loan on that date: `total`, `principal`, `interest`, `fees`, `penalties`, and `interest_days` on daily-interest loans. On a daily-interest loan, a repayment of at least `total` closes the loan by itself. From the due date, the full interest is owed.
- `POST /loans/`

  ```json
  { "member_id": 12, "product_id": 3, "principal_amount": "5000", "external_ref": "APP-LOAN-9" }
  ```

  The product's rate and fees always apply; the API can't override pricing. The same checks as the staff screen run: the client's limit, credit score, product min/max and affordability. The loan starts as `Pending` for your staff to approve.

### Repayments
- `GET /loans/{id}/repayments/` lists repayments from every channel (M-Pesa, manual and API).
- `POST /loans/{id}/repayments/`

  ```json
  { "amount": "3000", "payment_date": "2026-10-29", "payment_method": "mpesa", "reference": "QWE123RTY" }
  ```

  `payment_method` is one of `mpesa`, `bank` or `cash`.

  `reference` is required. Posting the same reference twice returns `409` and records nothing, so it is safe to retry a call that timed out.

  Any amount above what is owed goes to the client's other loans or wallet, following your organisation's settings.

### Documents and photos
Files are sent as `multipart/form-data` with a `file` part (PDF, JPG or PNG, up to 10 MB). Don't send `Content-Type: application/json` on these calls.

- `POST /members/{id}/documents/` with `kind`:
  - a KYC slot, which fills or replaces it on the client's record: `id_front`, `id_back`, `id_document`, `passport_photo`, `house_photo` (photos: JPG or PNG only), `kra_pin`, `business_licence`, `financial_statement`, `business_other`;
  - or a category, which adds a file to the client's documents: `id`, `payslip`, `statement`, `photo`, `agreement`, `other` (with an optional `title`).
- `GET /members/{id}/documents/` shows which KYC slots are filled and lists the client's other documents.
- `POST /loans/{id}/documents/` with `category` (`logbook`, `title_deed`, `photo`, `payslip`, `statement`, `id`, `agreement`, `other`), an optional `title`, and optionally `collateral` (the id of one of the loan's collateral items) to attach a logbook scan or item photo to that item. Guarantor files go with the guarantor (see Guarantors below).
- `GET /loans/{id}/documents/` lists them.

```bash
curl -X POST "$BASE/members/12/documents/" -H "X-Tenant: yourcode" -H "Authorization: Api-Key $KEY"      -F kind=id_front -F file=@id-front.jpg
```

### Collateral
- Send it with the application: `POST /loans/` accepts `collateral` (`{ "name", "type", "valuation", "registration_number", "logbook_number", "chassis_number", "serial_number", "make_model", "colour", "year_of_manufacture", "custom_fields" }`) and the product's `custom_fields`. The product's required fields are checked the same way as on the staff screen.
- Or add it afterwards: `POST /loans/{id}/collateral/` with the same fields, as JSON or as `multipart/form-data`. With multipart, send the item's files in the same call: name each file part after its category (`photo`, `logbook`, `title_deed`, `agreement`, `other`…) and repeat a part for several files. Send `custom_fields` as a JSON string. Every file is checked before anything is saved.

  ```bash
  curl -X POST "$BASE/loans/31/collateral/" -H "X-Tenant: yourcode" -H "Authorization: Api-Key $KEY" \
       -F name="Toyota Vitz" -F type=vehicle -F registration_number="KDA 123A" -F valuation=650000 \
       -F photo=@front.jpg -F photo=@back.jpg -F logbook=@logbook.pdf
  ```

- `GET /loans/{id}/collateral/` lists the items, each with its `documents`. `GET /loans/{id}/collateral/{cid}/` returns one.
- `POST /loans/{id}/collateral/{cid}/documents/` adds a file to an item: a `file` part, with an optional `category` (default `photo`) and `title`. `GET` on the same path lists the item's files.
- `PATCH /loans/{id}/collateral/{cid}/` corrects an item's details while the loan is `Pending`. After approval, changes go through your staff.
- Custody, release, valuation updates and sale stay with your staff.

### Guarantors
- `POST /loans/{id}/guarantors/` adds a guarantor: `full_name`, `phone_number`, `national_id`, and optionally `email`, `business_name` and `guaranteed_amount`. Send at least a name, phone number or ID number. Send it as JSON, or as multipart with the guarantor's files: `id_document` (ID or passport), `secondary_document` (logbook, title deed, business photo…) and `other_document`.
- `GET /loans/{id}/guarantors/` lists them, with `files` showing which documents are in. `GET /loans/{id}/guarantors/{gid}/` returns one.
- `PATCH /loans/{id}/guarantors/{gid}/` corrects details or adds or replaces their files (same fields and file parts) while the loan is `Pending`.

```bash
curl -X POST "$BASE/loans/31/guarantors/" -H "X-Tenant: yourcode" -H "Authorization: Api-Key $KEY" \
     -F full_name="John Kamau" -F phone_number=0722000111 -F national_id=12345678 -F id_document=@john-id.jpg
```

### M-Pesa payment prompt
Let a client pay from your website without typing your paybill:

- `POST /loans/{id}/stk-push/` with `{ "amount": "1500", "phone": "0712345678" }`. `phone` is optional (default: the client's registered number) and the amount must be whole shillings. Returns `202` with an `id`.
- `GET /stk-push/{id}/` returns `processing`, `completed`, `failed` or `unknown`. Poll every few seconds for up to two minutes.

The repayment posts itself when M-Pesa confirms, and a `repayment.received` webhook follows. Your M-Pesa paybill must be set up under Integrations → M-Pesa.

### SMS
Text anyone with a Kenyan mobile number, client or not, e.g. a sign-in code for your website:

- `POST /sms/` with `{ "phone": "+254712345678", "message": "Your sign-in code is 482913" }`. Needs the `sms:send` scope.
- `phone`: a Kenyan mobile (07…/01…, with 0, 254 or +254). `message`: at most 160 characters.
- It goes out through your own SMS setup (your sender ID, or the default) and uses your SMS units like any other message. Returns `202` with `id` and the `units` used.
- At most 3 messages to the same number in 10 minutes and 10 in a day (`429` with `Retry-After` past that).
- `409`: SMS is switched off in Settings → Notifications. `402`: your SMS units are used up. `502`: the SMS gateway refused it; try again shortly.

## Using it from your website

A typical "Apply now" form takes two calls from your server: find or register the client, then submit the application.

```php
<?php
// apply.php: your website's form posts here. The key stays on the server.
$base = "https://api.angabalokolumcredit.com/api/v1/partner";
$headers = [
    "X-Tenant: yourcode",
    "Authorization: Api-Key " . getenv("LENDPOINT_API_KEY"),
    "Content-Type: application/json",
];

function call($method, $url, $headers, $body = null) {
    $ch = curl_init($url);
    curl_setopt_array($ch, [CURLOPT_CUSTOMREQUEST => $method, CURLOPT_HTTPHEADER => $headers,
                            CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 20]);
    if ($body !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, json_encode($body));
    $data = json_decode(curl_exec($ch), true);
    $status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    return [$status, $data];
}

// 1. Find the client by phone, or register them.
[$s, $found] = call("GET", "$base/members/?phone=" . urlencode($_POST["phone"]), $headers);
if (!empty($found["results"])) {
    $memberId = $found["results"][0]["id"];
} else {
    [$s, $member] = call("POST", "$base/members/", $headers, [
        "first_name" => $_POST["first_name"], "last_name" => $_POST["last_name"],
        "phone_number" => $_POST["phone"], "id_number" => $_POST["id_number"],
    ]);
    $memberId = $member["id"];
}

// 2. Submit the loan application. It appears as Pending for your staff.
[$s, $loan] = call("POST", "$base/loans/", $headers, [
    "member_id" => $memberId, "product_id" => (int) $_POST["product_id"],
    "principal_amount" => $_POST["amount"],
]);
echo $s === 201 ? "Thank you, we have received your application." : "Sorry, please call us.";
```

Fill your form's product list from `GET /products/` so names and limits always match Angaba Credit. To tell the applicant when the loan is approved or disbursed, subscribe to the `loan.approved` and `loan.disbursed` webhooks below.

## Webhooks

Add a URL under **Webhooks** and pick the events you want. Angaba Credit POSTs JSON to that URL:

```json
{ "id": "6f1c…", "event": "loan.approved", "created_at": "2026-10-29T09:12:00+03:00",
  "tenant": "yourcode", "data": { "loan": { "id": 81, "loan_status": "Approved", "...": "..." } } }
```

**Events:**
- `member.created`, `member.activated`
- `loan.created`, `loan.approved`, `loan.rejected`, `loan.disbursed`, `loan.disbursement_failed`, `loan.overdue`, `loan.closed`, `loan.written_off`
- `repayment.received` (from any channel, including Paybill)

**Verify every message.** The header `X-Angaba Credit-Signature: t=<unix time>,v1=<hex>` is an HMAC-SHA256 of `"<t>.<raw body>"` using your webhook's signing secret:

```python
import hmac, hashlib, time

def verify(secret, raw_body, header):
    parts = dict(p.split("=", 1) for p in header.split(","))
    expected = hmac.new(secret.encode(), f"{parts['t']}.{raw_body}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"]) and abs(time.time() - int(parts["t"])) < 300
```

**Delivery rules:**
- Reply with any `2xx` within 10 seconds.
- Anything else is retried after 1 minute, 5 minutes, 30 minutes, 2 hours and 6 hours, then marked failed.
- After 50 failed deliveries in a row, the webhook is paused automatically.
- You can resend any failed delivery from the Deliveries screen.
- Use `X-Angaba Credit-Delivery` (the delivery id) to ignore duplicates.

Webhook URLs must be `https` and point to a public address.
