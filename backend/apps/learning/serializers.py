from rest_framework import serializers

from apps.pedagogy.models import Activity, Choice, Question, Sequence


class ChoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Choice
        fields = ['id', 'text']


class QuestionSerializer(serializers.ModelSerializer):
    choices = ChoiceSerializer(many=True, read_only=True)

    class Meta:
        model = Question
        fields = ['id', 'text', 'order', 'question_type', 'choices']


class QuizSerializer(serializers.ModelSerializer):
    questions = QuestionSerializer(many=True, read_only=True)

    class Meta:
        model = Activity
        fields = ['id', 'title', 'content', 'questions']


class StudentSequenceSerializer(serializers.ModelSerializer):
    """Serialize the sequence, chapter, and subject for the student notebook."""

    chapter_id = serializers.IntegerField(read_only=True)
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    subject_id = serializers.IntegerField(source='chapter.matiere_id', read_only=True)
    subject_name = serializers.CharField(source='chapter.matiere.name', read_only=True)

    class Meta:
        model = Sequence
        fields = ['id', 'name', 'chapter_id', 'chapter_name', 'subject_id', 'subject_name']