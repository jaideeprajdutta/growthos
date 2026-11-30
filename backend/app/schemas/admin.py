"""Schemas for the product owner's internal analytics view."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AnalyticsTotals(BaseModel):
    registeredUsers: int
    companiesCreated: int
    onboardingCompletedUsers: int
    researchStartedUsers: int
    researchCompletedUsers: int
    evidenceViewedUsers: int
    diagnosisStartedUsers: int
    diagnosisCompletedUsers: int
    opportunitiesCreated: int
    opportunitiesSelectedUsers: int
    experimentsCreated: int
    tasksCompleted: int
    measurementsRecorded: int
    outcomesReviewedUsers: int
    returningUsers: int


class AnalyticsFunnelStep(BaseModel):
    key: str
    label: str
    fromEvent: str
    toEvent: str
    fromCount: int
    toCount: int
    convertedUsers: int
    conversionPct: float | None
    denominator: str


class AnalyticsDailyPoint(BaseModel):
    date: str
    events: int


class AdminAnalyticsOut(BaseModel):
    rangeDays: int
    fromDate: datetime
    toDate: datetime
    totals: AnalyticsTotals
    funnel: list[AnalyticsFunnelStep]
    daily: list[AnalyticsDailyPoint]
    notes: list[str]


FeedbackStatusFilter = Literal["new", "reviewing", "planned", "resolved", "rejected"]
FeedbackCategoryFilter = Literal["general", "bug", "feature"]
