from django.shortcuts import redirect, render

from users.dev_login import dev_login_users


def home(request):
    if request.user.is_authenticated:
        return redirect('home')
    return render(request, 'landing/home.html', {'dev_login_users': dev_login_users()})
