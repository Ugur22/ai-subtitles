from types import SimpleNamespace


class _Query:
    def __init__(self, table):
        self.table, self.filters, self.before = table, {}, None
        self.pending, self.one = None, False

    def select(self, _columns):
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def or_(self, expression):
        self.before = expression.split('lt."', 1)[1].rstrip('"')
        return self

    def single(self):
        self.one = True
        return self

    def insert(self, row):
        self.pending = ("insert", row)
        return self

    def update(self, fields):
        self.pending = ("update", fields)
        return self

    def execute(self):
        matches = [
            row for row in self.table.rows
            if all(row.get(key) == value for key, value in self.filters.items())
            and (self.before is None or row.get("validated_at") is None or row["validated_at"] < self.before)
        ]
        if self.pending is None:
            return SimpleNamespace(data=(matches[0] if matches else None) if self.one else matches)
        op, payload = self.pending
        self.table.writes.append(op)
        if op == "insert":
            self.table.rows.append(dict(payload))
            return SimpleNamespace(data=[payload])
        for row in matches:
            row.update(payload)
        self.table.changed += len(matches)
        return SimpleNamespace(data=matches)


class KeysTable:
    def __init__(self, rows):
        self.rows, self.writes, self.changed = rows, [], 0

    def table(self, name):
        assert name == "user_api_keys"
        return _Query(self)


def install_keys_router(monkeypatch, keys_module, rows, verdict):
    table = KeysTable(rows)
    monkeypatch.setattr(keys_module.SupabaseService, "get_client", staticmethod(lambda: table))

    async def fake_encryption_key():
        return b"k" * 32

    async def fixed_verdict(_provider, _api_key):
        return verdict

    monkeypatch.setattr(keys_module, "get_encryption_key", fake_encryption_key)
    monkeypatch.setattr(keys_module, "encrypt_api_key", lambda key, _enc: f"enc:{key}")
    monkeypatch.setattr("services.encryption.decrypt_api_key", lambda cipher, _k: f"plain:{cipher}")
    monkeypatch.setattr(keys_module, "test_provider_key", verdict if callable(verdict) else fixed_verdict)
    return table
