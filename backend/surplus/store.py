"""Storage. DynamoDB on AWS (one table), a JSON file locally. Same interface, so the engine never knows which.

Every saved rescue carries a revision number, `rev`. A save only goes through if nobody else saved since it was
loaded; otherwise it raises Conflict and the caller starts again from the newer version.
"""
from __future__ import annotations

import json
import os
import threading
from decimal import Decimal
from pathlib import Path

from .errors import Conflict
from .paths import asset_dir


def load_seed() -> dict:
    return json.loads((asset_dir("data") / "seed_vijayawada.json").read_text(encoding="utf-8"))


def _plain(o):
    if isinstance(o, Decimal):
        return int(o) if o == int(o) else float(o)
    if isinstance(o, list):
        return [_plain(x) for x in o]
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    return o


class LocalStore:
    def __init__(self, path: str | None = None):
        self.path = Path(path or os.environ.get("SURPLUS_LOCAL_DB", "local_db.json"))
        self.lock = threading.Lock()
        if not self.path.exists():
            self.reset()

    def reset(self):
        seed = load_seed()
        self._write({"rescues": {}, "recipients": {r["id"]: r for r in seed["recipients"]},
                     "volunteers": {v["id"]: v for v in seed["volunteers"]}})

    def seed(self):
        """Reload recipients and volunteers, keep the rescues."""
        seed = load_seed()
        with self.lock:
            d = self._read()
            for kind in ("recipients", "volunteers"):
                d[kind].update({x["id"]: x for x in seed[kind]})
            self._write(d)

    def _read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, d: dict):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def get_rescue(self, rid: str) -> dict | None:
        return self._read()["rescues"].get(rid)

    def put_rescue(self, r: dict):
        with self.lock:
            d, rev = self._read(), int(r.get("rev", 0))
            if int(d["rescues"].get(r["id"], {}).get("rev", 0)) != rev:
                raise Conflict
            d["rescues"][r["id"]] = {**r, "rev": rev + 1}
            self._write(d)
        r["rev"] = rev + 1

    def list_rescues(self) -> list[dict]:
        return sorted(self._read()["rescues"].values(), key=lambda r: r["created_at"], reverse=True)

    def recipients(self) -> list[dict]:
        return list(self._read()["recipients"].values())

    def volunteers(self) -> list[dict]:
        return list(self._read()["volunteers"].values())

    def put_volunteer(self, v: dict):
        with self.lock:
            d = self._read()
            d["volunteers"][v["id"]] = v
            self._write(d)

    def put_donation(self, rec: dict):
        with self.lock:
            d = self._read()
            d.setdefault("donations", {})[rec["id"]] = rec
            self._write(d)

    def donations(self) -> list[dict]:
        return sorted(self._read().get("donations", {}).values(), key=lambda r: r["delivered_at"])


class DynamoStore:
    """Single table, pk = item type, sk = id (see docs/ARCHITECTURE.md):
    RESCUE/<rescue id>, RECIPIENT/<R01>, VOLUNTEER/<V01>, DONATION/<rescue id>#<drop id>.
    One query per type, which is enough for one city's rescues."""

    def __init__(self, table: str):
        import boto3
        from boto3.dynamodb.conditions import Attr, Key
        self.t = boto3.resource("dynamodb").Table(table)
        self.Key, self.Attr = Key, Attr

    def _all(self, pk: str) -> list[dict]:
        items, kw = [], {"KeyConditionExpression": self.Key("pk").eq(pk)}
        while True:
            r = self.t.query(**kw)
            items += [_plain(json.loads(i["doc"])) if "doc" in i else _plain(i) for i in r["Items"]]
            if "LastEvaluatedKey" not in r:
                return items
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]

    def _put(self, pk: str, obj: dict):
        self.t.put_item(Item={"pk": pk, "sk": obj["id"], "doc": json.dumps(obj)})

    def get_rescue(self, rid: str) -> dict | None:
        r = self.t.get_item(Key={"pk": "RESCUE", "sk": rid}).get("Item")
        return json.loads(r["doc"]) if r else None

    def put_rescue(self, r: dict):
        rev = int(r.get("rev", 0))
        unchanged = self.Attr("rev").eq(rev) if rev else self.Attr("rev").not_exists()
        item = {"pk": "RESCUE", "sk": r["id"], "rev": rev + 1, "doc": json.dumps({**r, "rev": rev + 1})}
        try:
            self.t.put_item(Item=item, ConditionExpression=unchanged)
        except self.t.meta.client.exceptions.ConditionalCheckFailedException:
            raise Conflict from None
        r["rev"] = rev + 1

    def list_rescues(self) -> list[dict]:
        return sorted(self._all("RESCUE"), key=lambda r: r["created_at"], reverse=True)

    def recipients(self) -> list[dict]:
        return self._all("RECIPIENT")

    def volunteers(self) -> list[dict]:
        return self._all("VOLUNTEER")

    def put_volunteer(self, v: dict):
        self._put("VOLUNTEER", v)

    def put_donation(self, rec: dict):
        self._put("DONATION", rec)

    def donations(self) -> list[dict]:
        return sorted(self._all("DONATION"), key=lambda r: r["delivered_at"])

    def reset(self):
        """Delete all rescues and donation records (demo data) and reload recipients and volunteers."""
        for pk in ("RESCUE", "DONATION"):
            for item in self._all(pk):
                self.t.delete_item(Key={"pk": pk, "sk": item["id"]})
        self.seed()

    def seed(self):
        s = load_seed()
        for r in s["recipients"]:
            self._put("RECIPIENT", r)
        for v in s["volunteers"]:
            self._put("VOLUNTEER", v)


_store = None


def get_store():
    global _store
    if _store is None:
        table = os.environ.get("TABLE_NAME")
        _store = DynamoStore(table) if table else LocalStore()
    return _store
