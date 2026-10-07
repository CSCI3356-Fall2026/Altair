from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib import messages
from django.shortcuts import redirect

ALLOWED_DOMAIN = 'bc.edu'


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        # Turn off username/password signups; Google is the only way in.
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return True

    def pre_social_login(self, request, sociallogin):
        data = sociallogin.account.extra_data
        email = (data.get('email') or '').lower()
        verified = data.get('email_verified') or data.get('verified_email')
        if not (verified and email.endswith('@' + ALLOWED_DOMAIN)):
            messages.error(request, 'Please sign in with your @bc.edu Google account.')
            raise ImmediateHttpResponse(redirect('landing'))
