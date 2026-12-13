from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q
from .forms import MpesaUploadForm
from .models import MpesaStatement
from analyzer.services.mpesa_parser_service import MpesaParserService
from analyzer.services.credit_score_service import CreditScoreService
from analyzer.services.vertex_ai_service import VertexAIService


def upload_statement(request):
    """Handle M-PESA statement upload and analysis"""
    
    if request.method == "POST":
        form = MpesaUploadForm(request.POST, request.FILES)
        
        if form.is_valid():
            # Save the uploaded file
            ms = form.save()
            
            try:
                # Step 1: Parse PDF and extract transactions
                print(" Parsing PDF...")
                parser_service = MpesaParserService()
                data = parser_service.extract_statement_data(ms.pdf_file.path)
                
                ms.raw_text = data["raw_text"]
                ms.transactions_json = data["transactions"]
                
                print(f"Extracted {len(ms.transactions_json)} transactions")
                
                # Step 2: Calculate credit score
                if len(ms.transactions_json) > 0:
                    print("Calculating credit score...")
                    score_service = CreditScoreService()
                    score_result = score_service.calculate_score(ms.transactions_json)
                    
                    # Use clamped_score instead of raw score (which can be negative)
                    ms.credit_score = score_result['clamped_score']
                    ms.decision = score_result['decision']
                    
                    print(f"Score: {ms.credit_score}, Decision: {ms.decision}")
                    
                    # Step 3: Generate AI summary
                    print("Generating AI summary...")
                    ai_service = VertexAIService()
                    ms.ai_summary = ai_service.generate_summary(
                        ms.transactions_json, 
                        score_result
                    )
                    
                    print("Summary generated")
                    
                else:
                    ms.ai_summary = "No transactions found in PDF"
                    ms.credit_score = 0
                    ms.decision = "review"
                    print(" No transactions extracted")
                
                ms.save()
                print("Statement saved to database")
                
                return redirect("mpesa_detail", ms.id)
                
            except Exception as e:
                print(f" Error processing statement: {e}")
                ms.ai_summary = f"Processing error: {str(e)}"
                ms.credit_score = 0
                ms.decision = "review"
                ms.save()
                return redirect("mpesa_detail", ms.id)
    else:
        form = MpesaUploadForm()
    
    return render(request, "upload_statement.html", {"form": form})


def mpesa_detail(request, pk):
    """Display statement analysis results"""
    ms = get_object_or_404(MpesaStatement, pk=pk)

    transactions = ms.transactions_json or []
    total_transactions = len(transactions)
    total_in = sum(t.get('paid_in', 0) for t in transactions)
    total_out = sum(t.get('paid_out', 0) for t in transactions)
    latest_transactions = transactions[:10]
   
    # Score colors for the gauge & card
    if ms.credit_score >= 80:
        score_color = "green"
        score_label = "Strong Profile"
    elif ms.credit_score >= 60:
        score_color = "blue"
        score_label = "Good Standing"
    elif ms.credit_score >= 50:
        score_color = "orange"
        score_label = "Moderate Profile"
    else:
        score_color = "red"
        score_label = "Needs Improvement"

    context = {
        'ms': ms,
        'transactions': latest_transactions,
        'total_transactions': total_transactions,
        'total_in': total_in,
        'total_out': total_out,
        'score_color': score_color,
        'score_label': score_label,
    }

    return render(request, "summary_detail.html", context)



def statement_list(request):
    """List all analyzed statements"""
    statements = MpesaStatement.objects.all().order_by('-uploaded_at')
    
    # Optional filtering
    decision_filter = request.GET.get('decision', None)
    if decision_filter:
        statements = statements.filter(decision=decision_filter)
    
    context = {
        'statements': statements,
        'decision_filter': decision_filter,
    }
    
    return render(request, "statement_list.html", context)