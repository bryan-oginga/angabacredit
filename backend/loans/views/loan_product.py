from loans.models.loan_product import LoanProduct
from loans.forms.loan_product import LoanProductForm
from django.shortcuts import render, get_object_or_404, redirect
from django.db import connection
from django.contrib.auth.decorators import login_required

def loan_product_list(request):
    tenant = connection.get_tenant()
    form = LoanProductForm()
    loan_products = LoanProduct.objects.all()
    return render(request, 'tenants/loan_product_list.html', {'loan_products': loan_products, 'form': form})

def loan_product_create(request):
    if request.method == 'POST':
        form = LoanProductForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('dashboard:loan_product_list')
    else:
        form = LoanProductForm()
    return render(request, 'tenants/loan_product_list.html', {'form': form})

def loan_product_update(request, pk):
    loan_product = get_object_or_404(LoanProduct, pk=pk)
    if request.method == 'POST':
        form = LoanProductForm(request.POST, instance=loan_product)
        if form.is_valid():
            form.save()
            return redirect('dashboard:loan_product_list')
    else:
        form = LoanProductForm(instance=loan_product)
    return render(request, 'tenants/loan_product_form.html', {'form': form})

def loan_product_delete(request, pk):
    loan_product = get_object_or_404(LoanProduct, pk=pk)
    if request.method == 'POST':
        loan_product.delete()
        return redirect('dashboard:loan_product_list')
    return render(request, 'tenants/loan_product_confirm_delete.html', {'loan_product': loan_product})