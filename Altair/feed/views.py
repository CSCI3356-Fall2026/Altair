from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from users.models import Profile


@login_required
def home(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)

    if not profile.is_complete:
        return redirect("profile_edit")
    
    return render(request, "feed/home.html")