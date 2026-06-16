from django.contrib import admin

from .models import Activation, GroupInvitation, GroupMembership, Sigil, SigilGroup, SigilNote, SigilShare, TargetGroup, UserPreference


admin.site.register(TargetGroup)
admin.site.register(Sigil)
admin.site.register(Activation)
admin.site.register(SigilGroup)
admin.site.register(GroupMembership)
admin.site.register(GroupInvitation)
admin.site.register(SigilShare)
admin.site.register(SigilNote)
admin.site.register(UserPreference)
