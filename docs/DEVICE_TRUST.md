# C4 local status enrollment

DeviceTrust is a host-side library. No listener, owner login, QR reader or mobile
key storage ships here. Keep existing bench credentials and demo data separate.

1. A trusted service opens DeviceTrust with a dedicated private directory on
   a local Linux filesystem and host founder or home. Exclude this directory
   from exports and backups. A restored old database can undo revocations.
2. After local owner authentication, call invite(). Show the single-use 64
   lowercase hex secret only in the local pairing UI together with the host
   certificate pin. Replacing an invitation invalidates the previous unused one.
3. A future phone adapter must verify pinned TLS before submitting the invitation
   to redeem() within 120 seconds. Keep the returned 32-hex device_id and
   64-hex token in platform secure storage. Never log, serialize to receipts,
   put in URLs or reuse across hosts. A copied bearer token can impersonate a phone.
4. Compare the full pending ID from devices() with the phone display. The local
   owner calls approve_status(id) within 120 seconds of redemption or revoke(id).
   Use a reliable host clock. Keep invite, approval, listing, receipts and revocation
   entirely outside remote handlers. A missing response requires fresh enrollment.
5. For each status read, the host selects STATUS and calls permits(Credential(id,
   token), STATUS). Deny on false or any error. Never cache approval. Apply Runtime
   policy separately. Only return minimal status on the protected channel.
   No control, memory, identity transfer or generic capability dispatch.
6. Revoke separately at each enrolled host. Local SQLite receipts include time,
   event and opaque ID for lifecycle events and authenticated decisions. They
   are private operational history, unencrypted and unsigned. Plan retention,
   rate limits, clock rollback handling and protected storage before deployment.
