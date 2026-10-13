from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout
from django.db import transaction
from django.views.decorators.http import require_POST

from .forms import ProfileForm
from .models import Profile

@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    is_onboarding = not profile.is_complete

    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        
        if form.is_valid():
            form.save()
            return redirect("home" if is_onboarding else "profile")
        
    else:
        form = ProfileForm(instance=profile)

    return render(request, "users/profile_form.html", {"form": form, "is_onboarding": is_onboarding,},)

@login_required
def profile_view(request, user_id=None):
    viewer_profile, _ = Profile.objects.get_or_create(user=request.user)

    if not viewer_profile.is_complete:
        return redirect("profile_edit")
    
    target_id = request.user.pk if user_id is None else user_id

    profile = get_object_or_404(
        Profile.objects
        .select_related("user")
        .prefetch_related("interests", "student_organizations"),
        user_id = target_id,
        user__is_active = True,
    )

    #unfinished profiles are not visible to other students:
    if not profile.is_complete:
        from django.http import Http404
        raise Http404("Profile unavailable.")
    
    return render(
        request,
        "users/profile_detail.html",
        {
            "profile": profile, 
            "is_owner": profile.user_id == request.user.pk,
            "display_name": (profile.user.get_full_name() or profile.user.username),
            "heading_name": (profile.user.first_name or profile.user.username),
        },
    )

@login_required
def account_settings(request):
    return render(request, "users/account_settings.html")

@login_required
@require_POST
def delete_account(request):
    if request.POST.get("confirmation") != "DELETE":
        return render(
            request, 
            "users/account_settings.html", 
            {"delete_error": "Type 'DELETE' to confirm account deletion."},
                      status=400,
        )
    
    with transaction.atomic():
        request.user.delete()

    logout(request)
    return redirect("landing")