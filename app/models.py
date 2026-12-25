from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Uuid,
    String,
    Text,
    Date,
    DateTime,
    ForeignKey,
    func,
    Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_google_sub", "google_sub", unique=True),)

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True
    )

    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True)

    hashed_password: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now()
    )

    urls: Mapped[list["URL"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan"
    )


class URL(Base):
    __tablename__ = "urls"
    __table_args__ = (Index("ix_urls_user_id_id", "user_id", "id"),)

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    short_code: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False
    )

    original_url: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now()
    )

    enabled: Mapped[bool] = mapped_column(server_default="true")

    click_count: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        nullable=False
    )

    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    owner: Mapped["User"] = relationship(
        back_populates="urls"
    )


class ClickEvent(Base):
    __tablename__ = "click_events"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    url_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("urls.id", ondelete="CASCADE"),
        nullable=False
    )

    clicked_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now()
    )

    __table_args__ = (
        Index("ix_click_events_clicked_at_id", "clicked_at", "id"),
        Index(
            "idx_click_events_url_id_clicked_at",
            "url_id",
            "clicked_at"
        ),
    )


class DailyClick(Base):
    __tablename__ = "daily_clicks"

    url_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("urls.id", ondelete="CASCADE"), primary_key=True
    )
    click_date: Mapped[date] = mapped_column(Date, primary_key=True)
    clicks: Mapped[int] = mapped_column(BigInteger, nullable=False)


class StreamReceipt(Base):
    __tablename__ = "stream_receipts"

    event_id = mapped_column(Uuid, primary_key=True)
    url_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("urls.id", ondelete="CASCADE"), index=True
    )


class PendingClick(Base):
    __tablename__ = "pending_clicks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    url_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("urls.id", ondelete="CASCADE"), index=True
    )
    clicked_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
