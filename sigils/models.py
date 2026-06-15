import base64
import binascii

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

ENCODED_TARGET_PREFIX = "b64:"


def encode_target(value):
    if not value or is_encoded_target(value):
        return value
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return ENCODED_TARGET_PREFIX + encoded


def decode_target(value):
    if not is_encoded_target(value):
        return value
    encoded = value[len(ENCODED_TARGET_PREFIX):]
    return base64.b64decode(encoded.encode("ascii"), validate=True).decode("utf-8")


def is_encoded_target(value):
    if not isinstance(value, str) or not value.startswith(ENCODED_TARGET_PREFIX):
        return False
    encoded = value[len(ENCODED_TARGET_PREFIX):]
    try:
        base64.b64decode(encoded.encode("ascii"), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, UnicodeEncodeError):
        return False
    return True


class TargetGroup(models.Model):
    DEFAULT_NAME = "No Group"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="target_groups")
    name = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="unique_target_group_per_user")
        ]

    def __str__(self):
        return self.name

    @classmethod
    def default_for(cls, user):
        return cls.objects.get_or_create(user=user, name=cls.DEFAULT_NAME)[0]

    @classmethod
    def for_user(cls, user):
        cls.default_for(user)
        return cls.objects.filter(user=user)


class Sigil(models.Model):
    class Status(models.TextChoices):
        NEEDS_IMAGE = "needs-image", "Needs image"
        READY = "ready", "Ready"
        ACTIVATED = "activated", "Activated"
        COMPLETE = "complete", "Complete"

    class Resolution(models.TextChoices):
        SUCCESS = "success", "Success"
        FAIL = "fail", "Fail"
        NOT_APPLICABLE = "not_applicable", "Not applicable"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sigils")
    target = models.TextField()
    image = models.ImageField(upload_to="sigils/%Y/%m/", blank=True)
    is_robofish = models.BooleanField(default=False)
    target_group = models.ForeignKey(TargetGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name="sigils")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.NEEDS_IMAGE)
    resolution = models.CharField(max_length=24, choices=Resolution.choices, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        if "target" in field_names:
            instance.target = decode_target(instance.target)
        return instance

    def __str__(self):
        return f"Sigil #{self.pk}"

    def save(self, *args, **kwargs):
        self.target = encode_target(self.target)
        try:
            super().save(*args, **kwargs)
        finally:
            self.target = decode_target(self.target)

    @property
    def has_image(self):
        return bool(self.image)

    def save(self, *args, **kwargs):
        if self.owner_id and not self.target_group_id:
            self.target_group = TargetGroup.default_for(self.owner)
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"target_group"}
        super().save(*args, **kwargs)

    def refresh_status(self, save=True):
        if self.completed_at:
            self.status = self.Status.COMPLETE
        elif self.activations.exists():
            self.status = self.Status.ACTIVATED
        elif self.image:
            self.status = self.Status.READY
        else:
            self.status = self.Status.NEEDS_IMAGE
        if save:
            self.save(update_fields=["status", "updated_at"])

    def mark_complete(self, resolution):
        self.resolution = resolution
        self.completed_at = timezone.now()
        self.status = self.Status.COMPLETE
        self.save(update_fields=["resolution", "completed_at", "status", "updated_at"])

    @classmethod
    def activation_candidates_for(cls, user):
        activated = Activation.objects.filter(sigil=OuterRef("pk"), user=user)
        active_groups = SigilGroup.objects.filter(memberships__user=user, memberships__status=GroupMembership.Status.ACTIVE)
        return (
            cls.objects.filter(
                Q(owner=user) | Q(shares__group__in=active_groups),
                image__gt="",
            )
            .exclude(status=cls.Status.COMPLETE)
            .annotate(user_has_activated=Exists(activated), activation_count=Count("activations", distinct=True))
            .filter(user_has_activated=False)
            .distinct()
        )


class UserPreference(models.Model):
    class NeedsImageViewMode(models.TextChoices):
        ORIGINAL = "original", "Original"
        OBSCURED_OG = "obscured-og", "Obscured-OG"
        OBSCURED_BK = "obscured-bk", "Obscured-BK"
        HASH_8 = "hash-8", "Hash 8"
        HASH_10 = "hash-10", "Hash 10"
        HASH_12 = "hash-12", "Hash 12"

    class NeedsImageFont(models.TextChoices):
        DEFAULT = "default", "Default"
        AIK_BKR = "aik-bkr", "Aik Bkr"
        CELESTIAL = "celestial", "Celestial"
        ENOCHIAN = "enochian", "Enochian"
        THEBAN = "theban", "Theban"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sigil_preferences")
    needs_image_view_mode = models.CharField(
        max_length=24,
        choices=NeedsImageViewMode.choices,
        default=NeedsImageViewMode.ORIGINAL,
    )
    needs_image_font = models.CharField(
        max_length=24,
        choices=NeedsImageFont.choices,
        default=NeedsImageFont.DEFAULT,
    )
    needs_image_force_uppercase = models.BooleanField(default=False)

    def __str__(self):
        return f"Sigil preferences for {self.user}"


class Activation(models.Model):
    sigil = models.ForeignKey(Sigil, on_delete=models.CASCADE, related_name="activations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activations")
    note = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    accuracy_meters = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["sigil", "user"], name="one_activation_per_user_per_sigil")
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.sigil.refresh_status(save=True)


class SigilGroup(models.Model):
    name = models.CharField(max_length=160)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="created_sigil_groups")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def active_members(self):
        return settings.AUTH_USER_MODEL.objects.filter(group_memberships__group=self, group_memberships__status=GroupMembership.Status.ACTIVE)


class GroupMembership(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"

    group = models.ForeignKey(SigilGroup, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_memberships")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "user"], name="unique_group_member")
        ]


class GroupInvitation(models.Model):
    group = models.ForeignKey(SigilGroup, on_delete=models.CASCADE, related_name="invitations")
    invited_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sigil_group_invitations")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_sigil_group_invitations")
    approved_by = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="approved_sigil_group_invitations", blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "invited_user"], name="unique_group_invitation")
        ]

    def clean(self):
        if self.group_id and self.invited_by_id:
            if not GroupMembership.objects.filter(group=self.group, user=self.invited_by, status=GroupMembership.Status.ACTIVE).exists():
                raise ValidationError("Inviter must be an active group member.")

    def has_all_approvals(self):
        active_ids = set(self.group.memberships.filter(status=GroupMembership.Status.ACTIVE).values_list("user_id", flat=True))
        approved_ids = set(self.approved_by.values_list("id", flat=True))
        return active_ids.issubset(approved_ids)

    def approve(self, user):
        if not GroupMembership.objects.filter(group=self.group, user=user, status=GroupMembership.Status.ACTIVE).exists():
            raise ValidationError("Only active members can approve invitations.")
        self.approved_by.add(user)
        if self.has_all_approvals():
            GroupMembership.objects.update_or_create(
                group=self.group,
                user=self.invited_user,
                defaults={"status": GroupMembership.Status.ACTIVE},
            )
            self.accepted_at = timezone.now()
            self.save(update_fields=["accepted_at"])


class SigilShare(models.Model):
    sigil = models.ForeignKey(Sigil, on_delete=models.CASCADE, related_name="shares")
    group = models.ForeignKey(SigilGroup, on_delete=models.CASCADE, related_name="sigil_shares")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sigil", "group"], name="unique_sigil_group_share")
        ]


class SigilNote(models.Model):
    sigil = models.ForeignKey(Sigil, on_delete=models.CASCADE, related_name="notes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
