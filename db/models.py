from datetime import datetime, date
from typing import Optional
from sqlalchemy import (
    BigInteger, Integer, Float, String, Text, Boolean,
    DateTime, Date, ForeignKey, UniqueConstraint, Index, JSON,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # GitHub repo ID
    full_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    language: Mapped[Optional[str]] = mapped_column(String(100))
    html_url: Mapped[Optional[str]] = mapped_column(Text)
    owner_login: Mapped[Optional[str]] = mapped_column(String(100))
    is_fork: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    snapshots: Mapped[list["RepositorySnapshot"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    ai_summaries: Mapped[list["AiSummary"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_repositories_language", "language"),
    )


class RepositorySnapshot(Base):
    __tablename__ = "repository_snapshots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)

    stars_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    forks_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    watchers_count: Mapped[Optional[int]] = mapped_column(Integer)
    open_issues_count: Mapped[Optional[int]] = mapped_column(Integer)
    network_count: Mapped[Optional[int]] = mapped_column(Integer)
    subscribers_count: Mapped[Optional[int]] = mapped_column(Integer)

    engagement_score: Mapped[Optional[float]] = mapped_column(Float)
    stars_delta_7d: Mapped[Optional[int]] = mapped_column(Integer)
    stars_delta_30d: Mapped[Optional[int]] = mapped_column(Integer)

    repository: Mapped["Repository"] = relationship(back_populates="snapshots")

    __table_args__ = (
        UniqueConstraint("repository_id", "snapshot_date", name="uq_snapshot_per_day"),
        Index("ix_snapshots_repo_date", "repository_id", "snapshot_date"),
    )


class AiSummary(Base):
    __tablename__ = "ai_summaries"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    period_type: Mapped[str] = mapped_column(String(10), nullable=False)  # weekly | monthly
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[Optional[str]] = mapped_column(String(100))
    tokens_used: Mapped[Optional[int]] = mapped_column(Integer)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    repository: Mapped["Repository"] = relationship(back_populates="ai_summaries")

    __table_args__ = (
        UniqueConstraint(
            "repository_id", "period_type", "period_start",
            name="uq_ai_summary_per_period",
        ),
    )


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    report_type: Mapped[str] = mapped_column(String(10), nullable=False)  # weekly | monthly
    language: Mapped[Optional[str]] = mapped_column(String(100))
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    content_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "report_type", "language", "period_start",
            name="uq_report_per_period",
        ),
    )


class JobMarketSnapshot(Base):
    """Aggregated count of open job postings per language, collected from external job market APIs (e.g. Adzuna)."""
    __tablename__ = "job_market_snapshots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    language: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    open_positions_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_salary: Mapped[Optional[float]] = mapped_column(Float)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "language", "source", "snapshot_date", name="uq_market_snapshot_per_day"
        ),
    )


class SignalRecord(Base):
    """A normalized signal (trend | pain | question) produced by a source adapter."""
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    signal_type: Mapped[str] = mapped_column(String(16), nullable=False)  # trend | pain | question
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Theme axis (see collector/signals/themes.py); the language axis is the snapshots' topic.
    themes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    metric: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    metric_label: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    # Only for sources that have them (GitHub issues); NULL otherwise.
    reactions_total: Mapped[Optional[int]] = mapped_column(Integer)
    comments_count: Mapped[Optional[int]] = mapped_column(Integer)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("source", "url", name="uq_signal_source_url"),
        Index("ix_signals_type_published", "signal_type", "published_at"),
        Index("ix_signals_source", "source"),
    )


class SignalSnapshot(Base):
    """Daily metric of a signal under a topic, to measure a theme's growth over weeks."""
    __tablename__ = "signal_snapshots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    signal_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("signals.id", ondelete="CASCADE"), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(100), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    metric: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("signal_id", "topic", "snapshot_date", name="uq_signal_snapshot_per_day"),
        Index("ix_signal_snapshots_topic_date", "topic", "snapshot_date"),
        Index("ix_signal_snapshots_signal_id", "signal_id"),
    )


class KeywordCheck(Base):
    """Free-space check of a keyword: how many repositories already cover it and the biggest one.

    One row per keyword per day (a repeated check the same day rewrites it).
    "Active" repositories are those not archived and pushed within `active_days`.
    """
    __tablename__ = "keyword_checks"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    keyword: Mapped[str] = mapped_column(String(100), nullable=False)
    check_date: Mapped[date] = mapped_column(Date, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active_days: Mapped[int] = mapped_column(Integer, nullable=False)
    total_repos: Mapped[int] = mapped_column(BigInteger, nullable=False)
    active_repos: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # Most starred repository of each group; NULL when the group is empty.
    top_name: Mapped[Optional[str]] = mapped_column(String(200))
    top_url: Mapped[Optional[str]] = mapped_column(String(512))
    top_stars: Mapped[Optional[int]] = mapped_column(Integer)
    top_pushed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    top_active_name: Mapped[Optional[str]] = mapped_column(String(200))
    top_active_url: Mapped[Optional[str]] = mapped_column(String(512))
    top_active_stars: Mapped[Optional[int]] = mapped_column(Integer)
    top_active_pushed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("keyword", "check_date", name="uq_keyword_check_per_day"),
        Index("ix_keyword_checks_keyword_checked", "keyword", "checked_at"),
    )


class CollectorRun(Base):
    """Tracks each collector execution for observability."""
    __tablename__ = "collector_runs"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    # github | adzuna | remoteok | signals:<name>. GitHub keeps one row per language.
    source: Mapped[str] = mapped_column(String(32), nullable=False, server_default="github")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    language: Mapped[Optional[str]] = mapped_column(String(100))
    repos_collected: Mapped[Optional[int]] = mapped_column(Integer)
    repos_updated: Mapped[Optional[int]] = mapped_column(Integer)
    # Generic count of what the run stored: repos, languages or signals.
    items_collected: Mapped[Optional[int]] = mapped_column(Integer)
    # running | success | partial | error | skipped
    status: Mapped[str] = mapped_column(String(20), default="running")
    error_message: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (Index("ix_collector_runs_source_started", "source", "started_at"),)
