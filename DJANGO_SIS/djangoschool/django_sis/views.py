from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout
from django.contrib.auth.views import PasswordChangeView
from django.contrib.auth.signals import user_logged_in
from django.urls import reverse_lazy
from .forms import CustomPasswordChangeForm
from django.utils import timezone
from django.utils.functional import SimpleLazyObject
from admission.models import Teacher, LearningPeriod

# @login_required
def home(request):
    user = request.user

    if not user.is_authenticated:
        return render(request, 'index_new.html')

    is_teacher = user.groups.filter(name="Teachers").exists()
    dorm_mentor = user.groups.filter(name="Dorm Mentor").exists()
    counselor = user.groups.filter(name="Counselor").exists()

    # Teacher AND staff/admin → general dashboard
    if is_teacher and user.is_staff:
        return render(request, 'index_new.html')

    # Teacher only (not staff) → gradebook dashboard
    if is_teacher or dorm_mentor or counselor:
        return redirect('gb-index')

    # everyone else (non-teacher, including plain staff/admin) → general dashboard
    return render(request, 'index_new.html')

def logout_view(request):
    logout(request)
    return render(request, 'index_new.html')

# def gb_index(request):
#     user = request.user
#     is_homeroom = Class.objects.filter(
#             teacher__user=user,
#             is_home_class=True).exists()
#
#     return render(request, context)

class CustomPasswordChangeView(PasswordChangeView):
    form_class = CustomPasswordChangeForm
    template_name = 'registration/password_change.html'
    success_url = reverse_lazy('password_change_done')


# buat display current semester di navbar
def get_term_aktif():
    """Term (yang diatur admin, "Term N") yang rentang tanggalnya mencakup hari ini, atau None."""
    today = timezone.localdate()
    return LearningPeriod.objects.filter(
        period_name__istartswith='term', date_start__lte=today, date_end__gte=today,
    ).select_related('academic_year').first()


def get_semester_aktif():
    """Semester tempat term aktif berada (overlap tanggal), atau None kalau tidak ada term aktif."""
    term = get_term_aktif()
    if not term:
        return None
    return LearningPeriod.objects.filter(
        period_name__istartswith='semester', academic_year=term.academic_year,
        date_start__lte=term.date_end, date_end__gte=term.date_start,
    ).select_related('academic_year').order_by('date_start').first()


def periode_aktif(request):
    """Context processor: {{ semester_aktif }} di semua template. Query hanya jalan kalau dipakai."""
    return {'semester_aktif': SimpleLazyObject(get_semester_aktif)}