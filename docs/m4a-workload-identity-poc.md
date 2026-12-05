# M4a offline PoC: a role is not a workload identity

The normal [preview staging](m4-case-preview.md) and verification commands are unchanged.
This opt-in example adds a test boundary in front of the real SQLite stage operation.
The fixture caller is supplied separately from the requested import run. It models a
caller identity **already verified by a trusted boundary**; passing an arbitrary
string or creating a Python object does not authenticate a real workload.

- Two fixture workloads have the same staging role. Only the designated workload
  is allowed to call the writer. The other request is denied before opening the
  writer; the previous preview and database bytes remain unchanged.
- The authorized workload must still pass existing stage checks. The audited events
  separate denied, rejected by the writer, staged, and idempotent attempts.
- The tests inspect structured events held in memory. This is not durable or
  tamper-evident audit, a Keycloak/AWS integration, or a system-wide restriction.
  The original local operator CLI remains outside the example boundary.

Run without containers, external credentials, a network listener or real data:

```sh
python -m unittest discover -s tests -p 'test_preview_workload_identity.py' -v
```

**日本語メモ：** 閲覧用コピーの中身が正しいかと、どの実行元が差し替えを
試みたかは別の確認です。同じ権限ロールでも、許可された模擬実行元だけが
差し替えられることを、一時的なSQLiteデータと監査イベントで確認します。
