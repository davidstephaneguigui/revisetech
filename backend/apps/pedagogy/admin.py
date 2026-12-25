from django.contrib import admin

from .models import (
    Activity,
    Chapter,
    Choice,
    Matiere,
    PlannedSession,
    Question,
    Sequence,
    Session,
    SessionActivity,
    SessionPhase,
)


@admin.register(Matiere)
class MatiereAdmin(admin.ModelAdmin):
    list_display = ("name", "creator", "color_hex", "credits_total")
    search_fields = ("name",)


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ("name", "matiere")
    list_filter = ("matiere",)
    search_fields = ("name",)


@admin.register(Sequence)
class SequenceAdmin(admin.ModelAdmin):
    list_display = ("name", "chapter", "creator", "status", "program_rank")
    list_filter = ("status", "chapter__matiere", "chapter")
    search_fields = ("name", "tags", "creator__username")
    list_select_related = ("chapter", "chapter__matiere", "creator")


@admin.register(PlannedSession)
class PlannedSessionAdmin(admin.ModelAdmin):
    list_display = (
        "sequence",
        "order",
        "name",
        "session_type",
        "is_movable",
        "is_postponable",
    )
    list_filter = ("session_type", "is_movable", "is_postponable")
    search_fields = ("name", "sequence__name")
    list_select_related = ("sequence",)


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sequence",
        "order",
        "session_type",
        "is_validated",
    )
    list_filter = ("is_validated", "session_type")
    search_fields = ("name", "sequence__name")
    list_select_related = ("sequence",)


class SessionActivityInline(admin.TabularInline):
    model = SessionActivity
    extra = 0
    fields = (
        "activity",
        "order",
        "is_movable",
        "is_postponable",
        "is_deletable",
        "is_validated",
        "validated_by",
        "validated_at",
    )


@admin.register(SessionActivity)
class SessionActivityAdmin(admin.ModelAdmin):
    list_display = (
        "session",
        "activity",
        "order",
        "is_validated",
        "is_movable",
        "is_postponable",
        "is_deletable",
    )
    list_filter = (
        "is_validated",
        "is_movable",
        "is_postponable",
        "is_deletable",
    )
    search_fields = ("session__name", "session__sequence__name", "activity__title")
    list_select_related = (
        "session",
        "session__sequence",
        "activity",
        "validated_by",
    )


@admin.register(SessionPhase)
class SessionPhaseAdmin(admin.ModelAdmin):
    list_display = (
        "session",
        "order",
        "name",
        "duration_minutes",
        "activity",
    )
    list_filter = ("session__sequence",)
    search_fields = ("name", "instructions", "session__name", "activity__title")
    list_select_related = ("session", "session__sequence", "activity")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "activity_type",
        "nature",
        "is_local",
        "classe",
        "creator",
        "is_challenge",
    )
    list_filter = (
        "activity_type",
        "nature",
        "is_local",
        "classe",
        "is_challenge",
    )
    search_fields = (
        "title",
        "content",
        "context",
        "creator__username",
        "classe__name",
    )
    list_select_related = ("classe", "creator")
    inlines = (SessionActivityInline,)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("__str__", "activity", "question_type", "notion", "order")
    list_filter = ("question_type", "activity")
    search_fields = ("text", "notion", "correction", "activity__title")
    list_select_related = ("activity",)


@admin.register(Choice)
class ChoiceAdmin(admin.ModelAdmin):
    list_display = ("text", "question", "is_correct")
    list_filter = ("is_correct",)
    search_fields = ("text", "question__text")
    list_select_related = ("question",)
