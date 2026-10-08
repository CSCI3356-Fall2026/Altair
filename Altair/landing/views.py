from django.shortcuts import redirect, render


def home(request):
    if request.user.is_authenticated:
        return redirect('home')
    return render(request, 'landing/home.html')
