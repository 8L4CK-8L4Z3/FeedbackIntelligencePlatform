from django.contrib import admin

from apps.feedback.models import (
    GroupMergeHistory,
    PriorityCalculation,
    PriorityConfig,
    SentimentAnalysis,
    StatusHistory,
    Suggestion,
    SuggestionGroup,
    Theme,
    Vote,
)

admin.site.register(Theme)
admin.site.register(SuggestionGroup)
admin.site.register(Suggestion)
admin.site.register(Vote)
admin.site.register(StatusHistory)
admin.site.register(SentimentAnalysis)
admin.site.register(PriorityConfig)
admin.site.register(PriorityCalculation)
admin.site.register(GroupMergeHistory)
