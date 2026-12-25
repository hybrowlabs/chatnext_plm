# 14 – Extension registry, webhooks and API

## PLM Extension Registry

A settings record. PLM Administrator edits it; PLM Manager reads it.

**Add-ons** lists add-on apps with a title and description. Status and version are read from the site when the form opens. The list is for information: nothing in Chatnext PLM depends on it.

## Outbound webhooks

Add an endpoint under **Webhook Endpoints**. When a part revision, BOM, document or ECO changes state, a background job posts JSON to each enabled endpoint:

```json
{"event": "eco.in_approval", "doctype": "PLM ECO", "name": "ECO-2026-00001",
 "from_state": "Draft", "to_state": "In Approval", "user": "engineer@example.com"}
```

- Event names are `item_revision`, `bom`, `document` or `eco`, a dot, and the new state in lower case with `_` for spaces.
- Records created by **Import from Spreadsheet** send no event: hundreds of jobs at once would block the queue.
- **Events** takes one name or `*` pattern per line. Blank sends every event.
- With a signing secret, `X-PLM-Signature` is `sha256=` and the HMAC-SHA256 of the raw body.
- Only `https` URLs are accepted. Redirects are not followed.
- Each endpoint is tried once, with a 10 second timeout. A failure is written to the Error Log with the host name only. There is no retry.
- An endpoint whose signing secret cannot be read, for example after restoring a site with another encryption key, gets nothing until its secret is entered again: the event is not sent unsigned, and the Error Log names the host.

## API

[openapi.json](openapi.json) describes the whitelisted methods (OpenAPI 3.0). Rebuild it with `python3 scripts/build_openapi.py`; a test fails when it lists a method that no longer exists. Rebuild it after adding methods too. Parameter types are not described.

Methods that change data accept only POST. Any other request type is refused with 403. Methods that only read accept GET too.
