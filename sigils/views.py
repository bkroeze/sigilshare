import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    ActivationForm,
    BulkSigilForm,
    GroupForm,
    InviteForm,
    ShareForm,
    SigilCompleteForm,
    SigilImageForm,
    SigilNoteForm,
    SigilTargetGroupForm,
)
from .models import Activation, GroupInvitation, GroupMembership, Sigil, SigilGroup, SigilNote, SigilShare, TargetGroup
from .models import UserPreference
from .obscure import obscure_target


HASH_VIEW_MODES = {
    UserPreference.NeedsImageViewMode.HASH_8,
    UserPreference.NeedsImageViewMode.HASH_10,
    UserPreference.NeedsImageViewMode.HASH_12,
}
HASH_LIMITED_FONT_MODES = {
    UserPreference.NeedsImageFont.CELESTIAL,
    UserPreference.NeedsImageFont.ENOCHIAN,
    UserPreference.NeedsImageFont.THEBAN,
}
HASH_LIMITED_FONT_TRANSLATION = str.maketrans("0123456789ABCDEF", "ABCDEFGHIJKLMNOP")


def _deduplicate_display_chars(value):
    return "".join(dict.fromkeys(value))


def _visible_sigils(user):
    active_groups = SigilGroup.objects.filter(memberships__user=user, memberships__status=GroupMembership.Status.ACTIVE)
    return Sigil.objects.filter(Q(owner=user) | Q(shares__group__in=active_groups)).distinct()


def _needs_image_sigils(user):
    return Sigil.objects.filter(owner=user, status=Sigil.Status.NEEDS_IMAGE)


def _choose_needs_image_sigil(user):
    sigils = list(_needs_image_sigils(user))
    if not sigils:
        return None
    return random.choice(sigils)


def _choose_candidate(user):
    candidates = list(Sigil.activation_candidates_for(user))
    if not candidates:
        return None
    robofish = [s for s in candidates if s.is_robofish]
    if robofish and random.randint(1, 5) == 1:
        return random.choice(robofish)
    now = timezone.now()
    weighted = []
    for sigil in candidates:
        age_days = max((now - sigil.created_at).days, 0)
        weight = min(age_days + 1, 30)
        weighted.append((sigil, weight))
    return random.choices([item[0] for item in weighted], weights=[item[1] for item in weighted], k=1)[0]


def _display_preferences_for(user):
    return UserPreference.objects.get_or_create(user=user)[0]


def _save_display_preferences(request, preferences):
    mode = request.POST.get("mode", preferences.needs_image_view_mode)
    font = request.POST.get("font", preferences.needs_image_font)
    valid_modes = {choice[0] for choice in UserPreference.NeedsImageViewMode.choices}
    valid_fonts = {choice[0] for choice in UserPreference.NeedsImageFont.choices}
    if mode in valid_modes:
        preferences.needs_image_view_mode = mode
    if font in valid_fonts:
        preferences.needs_image_font = font
    if request.POST.get("mode") in HASH_VIEW_MODES and "font" not in request.POST:
        preferences.needs_image_font = UserPreference.NeedsImageFont.DEFAULT
    preferences.needs_image_force_uppercase = request.POST.get("force_uppercase") == "on"
    preferences.save(update_fields=["needs_image_view_mode", "needs_image_font", "needs_image_force_uppercase"])


def _display_target(target, preferences):
    if preferences.needs_image_view_mode == UserPreference.NeedsImageViewMode.ORIGINAL:
        display_target = target
    else:
        display_target = obscure_target(target, preferences.needs_image_view_mode)
    if (
        preferences.needs_image_view_mode in HASH_VIEW_MODES
        and preferences.needs_image_font in HASH_LIMITED_FONT_MODES
    ):
        return _deduplicate_display_chars(display_target.upper().translate(HASH_LIMITED_FONT_TRANSLATION))
    if preferences.needs_image_force_uppercase:
        display_target = display_target.upper()
    return display_target


def _display_context(preferences):
    return {
        "mode": preferences.needs_image_view_mode,
        "modes": UserPreference.NeedsImageViewMode.choices,
        "font": preferences.needs_image_font,
        "fonts": UserPreference.NeedsImageFont.choices,
        "force_uppercase": preferences.needs_image_force_uppercase,
    }


@login_required
def dashboard(request):
    visible = _visible_sigils(request.user)
    context = {
        "needs_image_count": _needs_image_sigils(request.user).count(),
        "ready_count": Sigil.activation_candidates_for(request.user).count(),
        "created_count": Sigil.objects.filter(owner=request.user).count(),
        "complete_count": visible.filter(status=Sigil.Status.COMPLETE).count(),
    }
    return render(request, "sigils/dashboard.html", context)


@login_required
def bulk_create(request):
    if request.method == "POST":
        form = BulkSigilForm(request.POST, user=request.user)
        if form.is_valid():
            targets = [line.strip() for line in form.cleaned_data["targets"].splitlines() if line.strip()]
            target_group = form.cleaned_data["target_group"]
            if form.cleaned_data["new_target_group"]:
                target_group = TargetGroup.objects.get_or_create(
                    user=request.user,
                    name=form.cleaned_data["new_target_group"],
                )[0]
            for target in targets:
                Sigil.objects.create(
                    owner=request.user,
                    target=target,
                    target_group=target_group,
                    is_robofish=form.cleaned_data["is_robofish"],
                )
            messages.success(request, f"Created {len(targets)} sigils.")
            return redirect("sigils:needs_images")
    else:
        form = BulkSigilForm(user=request.user)
    return render(request, "sigils/bulk_create.html", {"form": form})


@login_required
def needs_images(request):
    preferences = _display_preferences_for(request.user)
    if request.method == "POST":
        _save_display_preferences(request, preferences)
        return redirect("sigils:needs_images")

    sigils = _needs_image_sigils(request.user)
    rows = []
    for sigil in sigils:
        rows.append({"sigil": sigil, "display_target": _display_target(sigil.target, preferences)})
    context = {"rows": rows}
    context.update(_display_context(preferences))
    return render(
        request,
        "sigils/needs_images.html",
        context,
    )


@login_required
def random_needs_image(request):
    sigil = _choose_needs_image_sigil(request.user)
    if sigil is None:
        return redirect("sigils:needs_images")
    return redirect("sigils:detail", pk=sigil.pk)


@login_required
def sigil_detail(request, pk):
    sigil = get_object_or_404(_visible_sigils(request.user), pk=pk)
    preferences = _display_preferences_for(request.user)
    if request.method == "POST" and request.POST.get("display_preferences") == "1":
        _save_display_preferences(request, preferences)
        return redirect("sigils:detail", pk=sigil.pk)

    can_edit_target_group = sigil.owner_id == request.user.id
    is_target_group_update = request.method == "POST" and request.POST.get("target_group_update") == "1"
    target_group_form = SigilTargetGroupForm(
        request.POST if is_target_group_update and can_edit_target_group else None,
        instance=sigil,
        user=request.user,
    )
    if is_target_group_update:
        if not can_edit_target_group:
            raise PermissionDenied
        if target_group_form.is_valid():
            target_group_form.save()
            messages.success(request, "Target group updated.")
            return redirect("sigils:detail", pk=sigil.pk)

    is_note_create = request.method == "POST" and not is_target_group_update
    note_form = SigilNoteForm(request.POST if is_note_create else None)
    if is_note_create and note_form.is_valid():
        note = note_form.save(commit=False)
        note.sigil = sigil
        note.user = request.user
        note.save()
        return redirect("sigils:detail", pk=sigil.pk)
    context = {
        "sigil": sigil,
        "note_form": note_form,
        "target_group_form": target_group_form,
        "can_edit_target_group": can_edit_target_group,
        "display_target": _display_target(sigil.target, preferences),
    }
    context.update(_display_context(preferences))
    return render(request, "sigils/detail.html", context)


@login_required
def attach_image(request, pk):
    sigil = get_object_or_404(Sigil, pk=pk, owner=request.user)
    preferences = _display_preferences_for(request.user)
    if request.method == "POST" and request.POST.get("display_preferences") == "1":
        _save_display_preferences(request, preferences)
        return redirect("sigils:attach_image", pk=sigil.pk)

    if request.method == "POST":
        form = SigilImageForm(request.POST, request.FILES, instance=sigil)
        if form.is_valid():
            sigil = form.save()
            sigil.refresh_status()
            context = {"sigil": sigil, "display_target": _display_target(sigil.target, preferences)}
            context.update(_display_context(preferences))
            return render(request, "sigils/image_confirm.html", context)
    else:
        form = SigilImageForm(instance=sigil)
    context = {"sigil": sigil, "form": form, "display_target": _display_target(sigil.target, preferences)}
    context.update(_display_context(preferences))
    return render(request, "sigils/attach_image.html", context)


@login_required
def complete_sigil(request, pk):
    sigil = get_object_or_404(_visible_sigils(request.user), pk=pk)
    form = SigilCompleteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        sigil.mark_complete(form.cleaned_data["resolution"])
        return redirect("sigils:detail", pk=sigil.pk)
    return render(request, "sigils/complete.html", {"sigil": sigil, "form": form})


@login_required
def share_sigil(request, pk):
    sigil = get_object_or_404(Sigil, pk=pk, owner=request.user)
    form = ShareForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        SigilShare.objects.filter(sigil=sigil).delete()
        for group in form.cleaned_data["groups"]:
            SigilShare.objects.get_or_create(sigil=sigil, group=group)
        return redirect("sigils:detail", pk=sigil.pk)
    form.fields["groups"].initial = sigil.shares.values_list("group_id", flat=True)
    return render(request, "sigils/share.html", {"sigil": sigil, "form": form})


@login_required
def activation_feed(request):
    sigil = _choose_candidate(request.user)
    return render(request, "sigils/activation_feed.html", {"sigil": sigil})


@login_required
def confirm_activation(request, pk):
    sigil = get_object_or_404(Sigil.activation_candidates_for(request.user), pk=pk)
    form = ActivationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        activation = form.save(commit=False)
        activation.sigil = sigil
        activation.user = request.user
        activation.save()
        messages.success(request, "Activation recorded.")
        if request.POST.get("continue") == "1":
            return redirect("sigils:activation_feed")
        return redirect("sigils:dashboard")
    return render(request, "sigils/confirm_activation.html", {"sigil": sigil, "form": form})


@login_required
def groups(request):
    groups_qs = SigilGroup.objects.filter(memberships__user=request.user, memberships__status=GroupMembership.Status.ACTIVE).distinct()
    return render(request, "sigils/groups.html", {"groups": groups_qs})


@login_required
def group_new(request):
    form = GroupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        group = form.save(commit=False)
        group.creator = request.user
        group.save()
        GroupMembership.objects.create(group=group, user=request.user, status=GroupMembership.Status.ACTIVE)
        return redirect("sigils:group_detail", pk=group.pk)
    return render(request, "sigils/group_form.html", {"form": form})


@login_required
def group_detail(request, pk):
    group = get_object_or_404(SigilGroup, pk=pk, memberships__user=request.user, memberships__status=GroupMembership.Status.ACTIVE)
    pending_invitations = group.invitations.filter(accepted_at__isnull=True).annotate(approval_count=Count("approved_by", distinct=True))
    return render(request, "sigils/group_detail.html", {"group": group, "pending_invitations": pending_invitations})


@login_required
def group_invite(request, pk):
    group = get_object_or_404(SigilGroup, pk=pk, memberships__user=request.user, memberships__status=GroupMembership.Status.ACTIVE)
    form = InviteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        invitation, _ = GroupInvitation.objects.get_or_create(group=group, invited_user=form.user, defaults={"invited_by": request.user})
        invitation.approve(request.user)
        return redirect("sigils:group_detail", pk=group.pk)
    return render(request, "sigils/group_invite.html", {"group": group, "form": form})


@login_required
def approve_invitation(request, pk):
    invitation = get_object_or_404(GroupInvitation, pk=pk)
    if request.method != "POST":
        raise PermissionDenied
    invitation.approve(request.user)
    return redirect("sigils:group_detail", pk=invitation.group.pk)


@login_required
def tracker(request):
    sigils = _visible_sigils(request.user).annotate(activation_count=Count("activations", distinct=True))
    status = request.GET.get("status", "activated")
    if status:
        sigils = sigils.filter(status=status)
    target_group = request.GET.get("target_group", "")
    if target_group and target_group.isdigit():
        sigils = sigils.filter(target_group_id=target_group)
    groups = TargetGroup.objects.filter(sigils__in=_visible_sigils(request.user)).distinct()
    return render(request, "sigils/tracker.html", {"sigils": sigils, "status": status, "target_group": target_group, "target_groups": groups})


@login_required
def leaderboards(request):
    User = get_user_model()
    users = User.objects.annotate(
        sigils_created=Count("sigils", distinct=True),
        sigils_activated=Count("activations", distinct=True),
        activated_not_complete=Count("sigils", filter=Q(sigils__status=Sigil.Status.ACTIVATED), distinct=True),
    ).order_by("-sigils_created")
    completed = Sigil.objects.filter(completed_at__isnull=False).annotate(
        time_to_complete=ExpressionWrapper(F("completed_at") - F("created_at"), output_field=DurationField())
    )
    avg_time = completed.aggregate(value=Avg("time_to_complete"))["value"]
    return render(request, "sigils/leaderboards.html", {"users": users, "avg_time": avg_time})
