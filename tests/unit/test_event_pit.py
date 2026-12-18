from datetime import date, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from stock_db.base import Base
from stock_db.models import EventFeed
from stock_db.repositories.market import EventFeedRepository


def test_event_as_of_query_excludes_future_and_unknown_publication_timestamps():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            EventFeed(
                symbol="000001",
                event_date=date(2026, 12, 18),
                event_type="announcement",
                title="已发布公告",
                published_at=datetime(2026, 12, 17, 10, 0),
                source_provider="akshare",
                upstream_provider="eastmoney",
                source_url="https://example.invalid/earlier",
            ),
            EventFeed(
                symbol="000001",
                event_date=date(2026, 12, 20),
                event_type="earnings",
                title="未来发布事件",
                published_at=datetime(2026, 12, 19, 10, 0),
                source_provider="akshare",
                upstream_provider="eastmoney",
            ),
            EventFeed(
                symbol="000001",
                event_date=date(2026, 12, 16),
                event_type="repurchase",
                title="发布时间缺失",
                published_at=None,
                source_provider="unknown",
                upstream_provider="unknown",
            ),
        ])
        session.flush()
        rows = EventFeedRepository(session).for_symbols_as_of(
            ["000001"], datetime(2026, 12, 18, 9, 30)
        )
        assert [row.title for row in rows] == ["已发布公告"]
    engine.dispose()
