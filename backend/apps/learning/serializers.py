import random

from rest_framework import serializers

from apps.pedagogy.models import Activity, Choice, Question, Sequence


class ChoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Choice
        fields = ['id', 'text']


class QuestionSerializer(serializers.ModelSerializer):
    choices = ChoiceSerializer(many=True, read_only=True)
    items = serializers.SerializerMethodField()
    blank_count = serializers.SerializerMethodField()
    input_mode = serializers.SerializerMethodField()
    positions = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = [
            'id', 'text', 'order', 'question_type', 'choices', 'items',
            'blank_count', 'input_mode', 'positions',
        ]

    def get_input_mode(self, obj):
        return obj.payload.get("input_mode", "text")

    def get_positions(self, obj):
        if obj.question_type != "POSITION_SLOTS":
            return []
        return [
            position.get("label", "")
            for position in obj.payload.get("positions", [])
        ]

    def get_items(self, obj):
        if obj.question_type != "ORDER_WORDS":
            return []
        words = list(obj.payload.get("words", []))
        if len(words) < 2:
            return words
        shuffled = words[:]
        random.Random(obj.pk).shuffle(shuffled)
        if shuffled == words:
            shuffled = words[1:] + words[:1]
        return shuffled

    def get_blank_count(self, obj):
        if obj.question_type != "FILL_BLANK":
            return 0
        return len(obj.payload.get("answers", []))


class QuizSerializer(serializers.ModelSerializer):
    questions = QuestionSerializer(many=True, read_only=True)

    class Meta:
        model = Activity
        fields = ['id', 'title', 'context', 'objective', 'content', 'questions']


class StudentSequenceSerializer(serializers.ModelSerializer):
    """Serialize the sequence, chapter, and subject for the student notebook."""

    chapter_id = serializers.IntegerField(read_only=True)
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    subject_id = serializers.IntegerField(source='chapter.matiere_id', read_only=True)
    subject_name = serializers.CharField(source='chapter.matiere.name', read_only=True)
    is_test = serializers.SerializerMethodField()

    def get_is_test(self, obj):
        """A sequence under review is shown as a test version."""
        return obj.status == "SUBMITTED"

    class Meta:
        model = Sequence
        fields = [
            'id', 'name', 'chapter_id', 'chapter_name',
            'subject_id', 'subject_name', 'is_test',
        ]