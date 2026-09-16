from django.views.generic import TemplateView

from src.configuration.services import public_configuration


class HomeView(TemplateView):
    template_name = 'storefront/home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        language = self.request.COOKIES.get("language")
        if self.request.user.is_authenticated and self.request.user.preferred_language_id:
            language = self.request.user.preferred_language.code
        context['configuration'] = public_configuration(language)
        return context
