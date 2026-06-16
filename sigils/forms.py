from django import forms
from django.contrib.auth import get_user_model

from .models import Activation, GroupInvitation, Sigil, SigilGroup, SigilNote, TargetGroup


class BulkSigilForm(forms.Form):
    targets = forms.CharField(
        widget=forms.Textarea(attrs={
            "rows": 12,
            "placeholder": "One statement of intent per line",
            "class": "form-textarea",
        }),
        help_text="Enter one target per line.",
    )
    target_group = forms.ModelChoiceField(
        queryset=TargetGroup.objects.none(),
        empty_label=None,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    new_target_group = forms.CharField(
        required=False,
        max_length=160,
        widget=forms.TextInput(attrs={
            "class": "form-input",
            "placeholder": "Optional new group name",
        }),
    )
    is_robofish = forms.BooleanField(required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["target_group"].queryset = TargetGroup.for_user(user)
            self.fields["target_group"].initial = TargetGroup.default_for(user)

    def clean_new_target_group(self):
        return self.cleaned_data["new_target_group"].strip()


class SigilImageForm(forms.ModelForm):
    class Meta:
        model = Sigil
        fields = ["image"]
        widgets = {
            "image": forms.ClearableFileInput(attrs={"class": "form-input"}),
        }


class SigilNoteForm(forms.ModelForm):
    class Meta:
        model = SigilNote
        fields = ["body"]
        widgets = {
            "body": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "Record an observation...",
                "class": "form-textarea",
            }),
        }


class SigilCompleteForm(forms.Form):
    resolution = forms.ChoiceField(
        choices=Sigil.Resolution.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )


class SigilTargetGroupForm(forms.ModelForm):
    class Meta:
        model = Sigil
        fields = ["target_group"]
        widgets = {
            "target_group": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["target_group"].empty_label = None
        if user is not None:
            self.fields["target_group"].queryset = TargetGroup.for_user(user)
            self.fields["target_group"].initial = self.instance.target_group or TargetGroup.default_for(user)


class ActivationForm(forms.ModelForm):
    class Meta:
        model = Activation
        fields = ["note", "latitude", "longitude", "accuracy_meters"]
        widgets = {
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "accuracy_meters": forms.HiddenInput(),
            "note": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Any impressions from this activation?",
                "class": "form-textarea",
            }),
        }


class GroupForm(forms.ModelForm):
    class Meta:
        model = SigilGroup
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-input"}),
        }


class InviteForm(forms.Form):
    username_or_email = forms.CharField(
        max_length=254,
        widget=forms.TextInput(attrs={"class": "form-input"}),
    )

    def clean_username_or_email(self):
        value = self.cleaned_data["username_or_email"].strip()
        User = get_user_model()
        user = User.objects.filter(username=value).first() or User.objects.filter(email=value).first()
        if not user:
            raise forms.ValidationError("No user found with that username or email.")
        self.user = user
        return value


class ShareForm(forms.Form):
    groups = forms.ModelMultipleChoiceField(
        queryset=SigilGroup.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["groups"].queryset = SigilGroup.objects.filter(
                memberships__user=user,
                memberships__status="active",
            ).distinct()
