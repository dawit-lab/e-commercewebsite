from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from store.forms import RegisterForm


@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('home')

    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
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

    return render(request, 'registration/register.html', {'form': form})


def health(request):
    from django.http import JsonResponse
    return JsonResponse({'status': 'ok'})


def models(request):
    # Minimal OpenAI-compatible model listing for clients probing /v1/models.
    from django.http import JsonResponse
    return JsonResponse({'object': 'list', 'data': []})
