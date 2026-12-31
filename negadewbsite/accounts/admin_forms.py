"""Forms for the custom Negade administrator interface."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from store.models import Category, Product

from .models import Notification
from .security import normalize_ip

User = get_user_model()


class AdminStyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css = field.widget.attrs.get('class', '')
            extra = (
                'admin-checkbox'
                if isinstance(field.widget, (forms.CheckboxInput, forms.RadioSelect))
                else 'admin-input'
            )
            field.widget.attrs['class'] = f'{css} {extra}'.strip()


class AdminCategoryForm(AdminStyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ('name', 'slug', 'icon', 'description', 'order')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].required = False
        self.fields['slug'].help_text = 'Leave blank to generate automatically from the name.'


class AdminProductForm(AdminStyledFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = (
            'name', 'category', 'shop', 'slug', 'short_description', 'description',
            'price', 'compare_at_price', 'stock', 'image', 'is_featured', 'is_active',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].required = False
        self.fields['shop'].required = False
        self.fields['image'].help_text = 'Static asset path (e.g. images/products/coffee.svg) or full URL.'


class AdminUserCreateForm(AdminStyledFormMixin, UserCreationForm):
    email = forms.EmailField(required=False)
    is_staff = forms.BooleanField(required=False, label='Staff access')

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'is_staff', 'password1', 'password2')


class AdminUserEditForm(AdminStyledFormMixin, UserChangeForm):
    password = None

    class Meta:
        model = User
        fields = (
            'username', 'email', 'first_name', 'last_name',
            'is_active', 'is_staff', 'is_superuser', 'groups',
        )


class AdminIpBlockForm(AdminStyledFormMixin, forms.Form):
    ip = forms.CharField(max_length=45, label='IP address')
    reason = forms.CharField(max_length=255, required=False, label='Reason')
    permanent = forms.BooleanField(required=False, label='Block permanently')

    def clean_ip(self):
        ip = normalize_ip(self.cleaned_data['ip'])
        if not ip:
            raise forms.ValidationError('Enter a valid IPv4 or IPv6 address.')
        return ip


class AdminNotificationForm(AdminStyledFormMixin, forms.ModelForm):
    recipient = forms.ModelChoiceField(
        queryset=User.objects.all(), required=False,
        help_text='Leave blank to notify every active account.',
    )

    class Meta:
        model = Notification
        fields = ('recipient', 'category', 'title', 'message', 'link')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['link'].required = False
