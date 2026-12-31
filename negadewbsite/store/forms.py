from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from accounts.captcha import CaptchaField, attach_captcha

from .models import Order, Payment, Product


class StyledFormMixin:
    """Adds consistent CSS classes and Bootstrap-friendly classes to form fields."""

    def _style_fields(self):
        for field in self.fields.values():
            css_class = field.widget.attrs.get('class', '')
            extra = (
                'form-check-input'
                if isinstance(field.widget, (forms.CheckboxInput, forms.RadioSelect))
                else 'form-control'
            )
            field.widget.attrs['class'] = f'{css_class} {extra}'.strip()


class StyledAuthenticationForm(StyledFormMixin, AuthenticationForm):
    captcha = CaptchaField()

    def __init__(self, *args, **kwargs):
        request = kwargs.get('request') or (args[0] if args else None)
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({'placeholder': 'Username', 'autofocus': True})
        self.fields['password'].widget.attrs.update({'placeholder': 'Password'})
        self._style_fields()
        if request is not None:
            attach_captcha(self, request)


class RegisterForm(StyledFormMixin, UserCreationForm):
    email = forms.EmailField(required=True, label='Email address')
    first_name = forms.CharField(max_length=30, required=False, label='First name')
    last_name = forms.CharField(max_length=150, required=False, label='Last name')
    captcha = CaptchaField()

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'password1', 'password2')

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)
        placeholders = {
            'username': 'Choose a username',
            'first_name': 'First name (optional)',
            'last_name': 'Last name (optional)',
            'email': 'you@example.com',
            'password1': 'Password',
            'password2': 'Confirm password',
        }
        for name, placeholder in placeholders.items():
            self.fields[name].widget.attrs.update({'placeholder': placeholder})
        self._style_fields()
        if request is not None:
            attach_captcha(self, request)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data.get('first_name', '')
        user.last_name = self.cleaned_data.get('last_name', '')
        if commit:
            user.save()
        return user


class CheckoutForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Order
        fields = (
            'full_name', 'email', 'phone', 'address', 'city', 'region',
            'location', 'latitude', 'longitude', 'notes',
        )
        widgets = {
            'address': forms.TextInput(attrs={'placeholder': 'Street address, apartment, etc.'}),
            'region': forms.TextInput(attrs={'placeholder': 'Region / State (optional)'}),
            'location': forms.TextInput(attrs={
                'placeholder': 'Area, sub-city/woreda, landmark or delivery directions',
            }),
            'notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Delivery notes (optional)'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['full_name'].widget.attrs.update({'placeholder': 'Full name'})
        self.fields['email'].widget.attrs.update({'placeholder': 'Email for order updates'})
        self.fields['phone'].widget.attrs.update({'placeholder': 'Phone number'})
        self.fields['city'].widget.attrs.update({'placeholder': 'City'})
        self.fields['location'].required = True
        self.fields['location'].label = 'Delivery location'
        self.fields['location'].help_text = (
            'Describe your delivery location (sub-city, landmark, or directions) so we can find you.'
        )
        self.fields['latitude'].required = False
        self.fields['longitude'].required = False
        self.fields['latitude'].widget.attrs.update({'placeholder': 'e.g. 9.0320 (optional)'})
        self.fields['longitude'].widget.attrs.update({'placeholder': 'e.g. 38.7469 (optional)'})
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        lat, lng = cleaned.get('latitude'), cleaned.get('longitude')
        if (lat is None) != (lng is None):
            raise forms.ValidationError('Provide both latitude and longitude, or neither.')
        return cleaned


class PaymentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ('method', 'sender_account', 'reference')
        widgets = {
            'sender_account': forms.TextInput(attrs={
                'placeholder': 'Your bank account name/number or Telebirr phone',
            }),
            'reference': forms.TextInput(attrs={
                'placeholder': 'Transfer / transaction reference number',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['method'].widget = forms.RadioSelect(choices=Payment.METHOD_CHOICES)
        self.fields['method'].label = 'Payment method'
        self.fields['reference'].help_text = (
            'Enter the transaction reference after transferring; an administrator will verify it.'
        )
        self._style_fields()


class ProductForm(StyledFormMixin, forms.ModelForm):
    """Form used by approved shop owners to manage their own catalogue."""

    class Meta:
        model = Product
        fields = (
            'category', 'name', 'short_description', 'description', 'price',
            'compare_at_price', 'stock', 'image', 'is_featured', 'is_active',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
