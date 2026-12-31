from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.security import record_failed_auth, record_successful_auth
from store.forms import RegisterForm


@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('home')

    form = RegisterForm(request.POST or None, request=request)
    if request.method == 'POST':
        username = request.POST.get('username', '')[:150]
        if form.is_valid():
            user = form.save()
            record_successful_auth(
                request, username=user.username, user=user, event_type='register_success',
            )
            login(request, user)
            messages.success(
                request,
                f'Welcome to Negade, {user.username}! Set up multi-factor authentication '
                'to protect your account.',
            )
            next_url = request.GET.get('next')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect('home')
        event_type = 'captcha_failed' if 'captcha' in form.errors else 'register_failed'
        record_failed_auth(
            request, username=username, event_type=event_type,
            details=f'Failed registration for {username or "unknown user"}',
        )

    return render(request, 'registration/register.html', {'form': form})


def health(request):
    from django.http import JsonResponse
    return JsonResponse({'status': 'ok'})


def models(request):
    # Minimal OpenAI-compatible model listing for clients probing /v1/models.
    from django.http import JsonResponse
    return JsonResponse({'object': 'list', 'data': []})
