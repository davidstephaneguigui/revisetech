from django.contrib import admin

from .models import (
    ActivitySelection,
    Classe,
    SessionCompletion,
    Suggestion,
    SuggestionRead,
)


@admin.register(Classe)
class ClasseAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "level",
        "specialty",
        "main_teacher",
        "code_invitation",
    )
    list_filter = ("level", "specialty")
    search_fields = ("name", "main_teacher__username")
    filter_horizontal = ("students", "sequences", "locked_sequences")


@admin.register(SessionCompletion)
class SessionCompletionAdmin(admin.ModelAdmin):
    list_display = (
        "classe",
        "session",
        "is_included",
        "is_locked",
        "is_completed",
        "prepared_at",
        "order",
    )
    list_filter = ("is_included", "is_locked", "is_completed", "classe")
    search_fields = ("classe__name", "session__name", "session__sequence__name")
    list_select_related = ("classe", "session", "session__sequence")


@admin.register(ActivitySelection)
class ActivitySelectionAdmin(admin.ModelAdmin):
    list_display = ("classe", "activity", "is_used", "order")
    list_filter = ("is_used", "classe")
    search_fields = ("classe__name", "activity__title")
    list_select_related = ("classe", "activity")


@admin.register(Suggestion)
class SuggestionAdmin(admin.ModelAdmin):
    list_display = (
        "teacher",
        "student",
        "classe",
        "activity",
        "session",
        "created_at",
    )
    list_filter = ("created_at",)
    search_fields = (
        "teacher__username",
        "student__username",
        "classe__name",
        "activity__title",
        "session__name",
    )
    list_select_related = ("teacher", "student", "classe", "activity", "session")


@admin.register(SuggestionRead)
class SuggestionReadAdmin(admin.ModelAdmin):
    list_display = ("suggestion", "student", "read_at", "is_cleared")
    list_filter = ("is_cleared",)
    search_fields = ("student__username", "suggestion__message")
    list_select_related = ("suggestion", "student")
