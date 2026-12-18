"""Generic repository helpers shared by every aggregate."""

from __future__ import annotations

from typing import Any, ClassVar, Generic, Iterable, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


class BaseRepository(Generic[ModelT]):
    """Common CRUD helpers for a single mapped class."""

    model: ClassVar[Any]

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # reads
    # ------------------------------------------------------------------
    def get(self, primary_key: Any) -> ModelT | None:
        return self.session.get(self.model, primary_key)

    def find(self, **filters: Any) -> list[ModelT]:
        stmt = select(self.model)
        if filters:
            stmt = stmt.where(*[self.model.__table__.c[k] == v for k, v in filters.items()])
        return list(self.session.scalars(stmt).all())

    def first(self, **filters: Any) -> ModelT | None:
        rows = self.find(**filters)
        return rows[0] if rows else None

    def count(self, **filters: Any) -> int:
        stmt = select(func.count()).select_from(self.model)
        if filters:
            stmt = stmt.where(*[self.model.__table__.c[k] == v for k, v in filters.items()])
        return int(self.session.scalar(stmt) or 0)

    def list(self, limit: int | None = None) -> list[ModelT]:
        stmt = select(self.model)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt).all())

    # ------------------------------------------------------------------
    # writes
    # ------------------------------------------------------------------
    def add(self, **values: Any) -> ModelT:
        instance = self.model(**values)
        self.session.add(instance)
        return instance

    def add_all(self, rows: Iterable[ModelT]) -> list[ModelT]:
        items = list(rows)
        self.session.add_all(items)
        return items

    def delete_where(self, **filters: Any) -> int:
        rows = self.find(**filters)
        for row in rows:
            self.session.delete(row)
        return len(rows)

    # ------------------------------------------------------------------
    # transaction control
    # ------------------------------------------------------------------
    def flush(self) -> None:
        self.session.flush()

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
