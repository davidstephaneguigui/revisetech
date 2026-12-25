from django.contrib import admin

from .models import (
    Badge,
    Result,
    StudentSequencePlan,
    StudentSessionPlan,
    WhiteboardSubmission,
)


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin):
    list_display = ("student", "activity", "score", "max_score", "date_attempt")
    list_filter = ("activity", "student")
    search_fields = ("student__username", "activity__title")
    list_select_related = ("student", "activity")


@admin.register(WhiteboardSubmission)
class WhiteboardSubmissionAdmin(admin.ModelAdmin):
    list_display = ("student", "activity", "submitted_at")
    list_filter = ("activity",)
    search_fields = ("student__username", "activity__title")
    list_select_related = ("student", "activity")


@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display = ("student", "sequence", "date_obtained")
    list_filter = ("sequence", "student")
    search_fields = ("student__username", "sequence__name")
    list_select_related = ("student", "sequence")


@admin.register(StudentSequencePlan)
class StudentSequencePlanAdmin(admin.ModelAdmin):
    list_display = ("student", "sequence", "position", "is_postponed", "updated_at")
    list_filter = ("is_postponed",)
    search_fields = ("student__username", "sequence__name")
    list_select_related = ("student", "sequence")


@admin.register(StudentSessionPlan)
class StudentSessionPlanAdmin(admin.ModelAdmin):
    list_display = ("student", "session", "position", "is_postponed", "updated_at")
    list_filter = ("is_postponed",)
    search_fields = ("student__username", "session__name", "session__sequence__name")
    list_select_related = ("student", "session", "session__sequence")
