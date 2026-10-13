from django.shortcuts import redirect, render
from django.contrib.auth.decorators import login_required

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
            return redirect("home")
        
    else:
        form = ProfileForm(instance=profile)

    return render(request, "users/profile_form.html", {"form": form, "is_onboarding": is_onboarding,},)
