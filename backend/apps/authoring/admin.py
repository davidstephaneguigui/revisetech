from django.contrib import admin

from .models import ActivityProposal, SequenceCollaboration


@admin.register(ActivityProposal)
class ActivityProposalAdmin(admin.ModelAdmin):
    list_display = ("activity", "teacher", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("activity__title", "teacher__username")
    list_select_related = ("activity", "teacher")


@admin.register(SequenceCollaboration)
class SequenceCollaborationAdmin(admin.ModelAdmin):
    list_display = (
        "sequence",
        "user",
        "status",
        "created_at",
        "decided_at",
        "decided_by",
    )
    list_filter = ("status",)
    search_fields = ("sequence__name", "user__username")
    list_select_related = ("sequence", "user", "decided_by")
