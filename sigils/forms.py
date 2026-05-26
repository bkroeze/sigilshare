from django import forms
from django.contrib.auth import get_user_model

from .models import Activation, GroupInvitation, Sigil, SigilGroup, SigilNote


class BulkSigilForm(forms.Form):
    targets = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 12, "placeholder": "One statement of intent per line"}),
        help_text="Enter one target per line.",
    )
    target_group = forms.CharField(max_length=160, required=False)
    is_robofish = forms.BooleanField(required=False)


class SigilImageForm(forms.ModelForm):
    class Meta:
        model = Sigil
        fields = ["image"]


class SigilNoteForm(forms.ModelForm):
    class Meta:
        model = SigilNote
        fields = ["body"]


class SigilCompleteForm(forms.Form):
    resolution = forms.ChoiceField(choices=Sigil.Resolution.choices)


class ActivationForm(forms.ModelForm):
    class Meta:
        model = Activation
        fields = ["note", "latitude", "longitude", "accuracy_meters"]
        widgets = {
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "accuracy_meters": forms.HiddenInput(),
            "note": forms.Textarea(attrs={"rows": 3}),
        }


class GroupForm(forms.ModelForm):
    class Meta:
        model = SigilGroup
        fields = ["name"]


class InviteForm(forms.Form):
    username_or_email = forms.CharField(max_length=254)

    def clean_username_or_email(self):
        value = self.cleaned_data["username_or_email"].strip()
        User = get_user_model()
        user = User.objects.filter(username=value).first() or User.objects.filter(email=value).first()
        if not user:
            raise forms.ValidationError("No user found with that username or email.")
        self.user = user
        return value


class ShareForm(forms.Form):
    groups = forms.ModelMultipleChoiceField(queryset=SigilGroup.objects.none(), required=False, widget=forms.CheckboxSelectMultiple)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["groups"].queryset = SigilGroup.objects.filter(
                memberships__user=user,
                memberships__status="active",
            ).distinct()
