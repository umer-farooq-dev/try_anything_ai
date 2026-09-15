from django.views.generic import TemplateView

from src.configuration.services import public_configuration


class HomeView(TemplateView):
    template_name = 'storefront/home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['configuration'] = public_configuration()
        return context
