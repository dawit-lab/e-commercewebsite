from django import forms

from store.forms import StyledFormMixin

from .models import Shop


class MfaMethodForm(StyledFormMixin, forms.Form):
    METHOD_CHOICES = [
        ('email', 'Email code (Gmail / my email address)'),
        ('authenticator', 'Google Authenticator app'),
    ]

    method = forms.ChoiceField(
        choices=METHOD_CHOICES,
        widget=forms.RadioSelect,
        label='Choose your authenticator',
        help_text='Every account must use multi-factor authentication to sign in.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class MfaCodeForm(StyledFormMixin, forms.Form):
    code = forms.CharField(
        max_length=6,
        min_length=6,
        strip=True,
        label='6-digit verification code',
        widget=forms.TextInput(attrs={
            'placeholder': '000000',
            'inputmode': 'numeric',
            'autocomplete': 'one-time-code',
            'autofocus': True,
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].widget.attrs['class'] = 'form-control mfa-code-input'


class ShopRegistrationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Shop
        fields = (
            'shop_name', 'business_type', 'email', 'phone', 'address', 'city',
            'country', 'description', 'id_document', 'trade_license', 'other_document',
        )
        widgets = {
            'shop_name': forms.TextInput(attrs={'placeholder': 'My Business Name'}),
            'email': forms.EmailInput(attrs={'placeholder': 'shop@example.com'}),
            'phone': forms.TextInput(attrs={'placeholder': '+251911000000'}),
            'address': forms.TextInput(attrs={'placeholder': 'Street address'}),
            'city': forms.TextInput(attrs={'placeholder': 'Addis Ababa'}),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'What do you sell?'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['id_document'].required = True
        self.fields['trade_license'].required = True
        self.fields['id_document'].help_text = 'Government ID of the shop owner (PDF, JPG, PNG)'
        self.fields['trade_license'].help_text = 'Valid trade / business licence (PDF, JPG, PNG)'
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        for field_name in ('id_document', 'trade_license', 'other_document'):
            upload = cleaned.get(field_name)
            if upload and upload.size > 10 * 1024 * 1024:
                self.add_error(field_name, 'File must be smaller than 10 MB.')
        return cleaned


class ShopReviewForm(StyledFormMixin, forms.Form):
    DECISION_CHOICES = [
        ('approved', 'Approve shop'),
        ('rejected', 'Reject application'),
    ]

    decision = forms.ChoiceField(choices=DECISION_CHOICES, widget=forms.RadioSelect)
    review_note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional note to the shop owner'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
