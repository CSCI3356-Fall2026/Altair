from django import forms
from .models import Connection, Message


class ConnectionRequestForm(forms.ModelForm):
    request_note = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Add an optional note to your connection request (max 300 characters)...",
                "maxlength": 300,
            }
        ),
        required=False,
        max_length=300,
        label="Optional Note",
    )

    class Meta:
        model = Connection
        fields = ["request_note"]


class MessageForm(forms.ModelForm):
    content = forms.CharField(
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Type your message...",
                "autocomplete": "off",
            }
        ),
        max_length=2000,
    )

    class Meta:
        model = Message
        fields = ["content"]
