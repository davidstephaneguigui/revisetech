from django.contrib import admin

from .models import ReviewAction


@admin.register(ReviewAction)
class ReviewActionAdmin(admin.ModelAdmin):
    list_display = (
        "sequence",
        "user",
        "action_type",
        "reason",
        "created_at",
    )
    list_filter = ("action_type", "reason")
    search_fields = ("sequence__name", "user__username", "comment")
    list_select_related = ("sequence", "user")
