"""Character-CNN, linear and interpretable baselines and statement-local inference policy."""
from dataclasses import replace
from datetime import date
from pathlib import Path
import json
import math
import re
import unicodedata
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from .categories import CATEGORIES, INFLOWS, OUTFLOWS
from .ledger import Transaction


# Phrase boundaries stop SAL inside SALE and FT inside GIFT. Multiword expressions
# run after punctuation normalization; debit-vs-credit filtering precedes matching.
PHRASES = {
    'salary': ('SAL', 'SALARY', 'PAYROLL', 'PAY ROLL', 'WAGES'),
    'business_receipt': ('SHOP COLLECTION', 'MERCHANT SETTLEMENT', 'TRADE RECEIPT', 'INVOICE PAYMENT'),
    'bank_profit': ('PROFIT PAID', 'PROFIT CREDIT', 'PROFIT ON', 'PLS PROFIT', 'SAVINGS RETURN', 'INTEREST CREDIT'),
    'dividend': ('DIVIDEND', 'DIV WARRANT', 'CDC PAYOUT'),
    'asset_sale_proceeds': ('VEHICLE SALE', 'SALE OF PLOT', 'DISPOSAL RECEIPT'),
    'gift_received': ('GIFT', 'EIDI'), 'loan_received': ('LOAN', 'QARZ', 'BORROWING'),
    'foreign_remittance': ('INWARD REMIT', 'INWARD REMITTANCE', 'HOME REMITTANCE', 'FOREIGN REMITTANCE', 'OVERSEAS FAMILY'),
    'refund': ('REFUND', 'REVERSAL', 'POS RETURN'),
    # Card and wallet purchases as NayaPay / SadaPay / bank apps word them ("POS Paid to ...", "Retail Payment Paid to
    # ...", "Online Paid to ..."): spending at a shop, petrol pump, pharmacy or website
    'household_expense': ('GROCERY', 'GROCERIES', 'SUPERMARKET', 'HOUSE RENT', 'POS PAID TO', 'RETAIL PAYMENT PAID TO',
                          'ONLINE PAID TO', 'POS PURCHASE', 'CARD PURCHASE'),
    'utility_bill': ('ELECTRICITY BILL', 'TELEPHONE BILL', 'MOBILE BILL', 'INTERNET BILL', 'GAS BILL', 'KE BILL', 'IESCO', 'LESCO', 'SNGPL', 'PTCL', 'JAZZ BILL'),
    'tax_paid': ('WHT', 'WITHHOLDING TAX', 'WITH HOLDING TAX', 'TAX DED', 'INCOME TAX', 'ADVANCE TAX', 'FED', 'EXCISE DUTY'),
    'zakat': ('ZAKAT', 'ZAKAT DED'), 'donation': ('DONATION', 'CHARITY PAYMENT', 'RELIEF FUND'),
    'asset_purchase': ('PLOT PURCHASE', 'VEHICLE PURCHASE', 'ASSET ACQUISITION'),
    'gift_given': ('GIFT', 'EIDI'), 'loan_given_or_repaid': ('LOAN', 'QARZ'),
    'investment': ('VPS', 'MUFAP', 'NCCPL', 'PSX', 'MUTUAL FUND'),
    'cash_withdrawal': ('ATM WDL', 'CASH WITHDRAWAL', 'ATM WITHDRAW', 'ATM WITHDRAWAL', 'CASH WD', '1LINK CASH'),
    'other_out': ('SERVICE FEE', 'BANK CHARGE', 'BANK CHARGES', 'ANNUAL FEE', 'PROCESSING FEE', 'ISSUANCE FEE'),
    'own_transfer': ('OWN ACCOUNT', 'SELF TRANSFER', 'IBFT SELF', 'IBG FT SELF', 'RAAST OWN'),
}
PATTERNS = {c: re.compile(r'\b(?:'+'|'.join(re.escape(p) for p in phrases)+r')\b') for c,phrases in PHRASES.items()}
GENERIC_WORDS = frozenset('A B IBFT IBG RAAST FT CHQ CLG CASH DEP DEPOSIT POS QR TRANSFER TRANSFERS PAYMENT PAY TO FROM RECEIVED SENT CREDIT DEBIT CR DR REF MOBILE ONLINE INWARD OUTWARD BANK AC ACCT ACCOUNT TRF TRANSACTION TXN ATM 1LINK VIA PKR MOB BK ALF'.split())
CONSEQUENTIAL = frozenset(('own_transfer','asset_purchase','asset_sale_proceeds','loan_received','loan_given_or_repaid','gift_received','gift_given','investment','foreign_remittance'))

def normalize(text: str) -> str:
    """Retain words and 1LINK, suppress reference numbers and punctuation."""
    s=unicodedata.normalize('NFKC', text).upper()
    s=re.sub(r'\bREF\s*\d+\b',' REF ',s)
    s=re.sub(r'\d{2,}',' ',s)
    return ' '.join(re.findall(r'[^\W_]+',s,flags=re.UNICODE))

def fallback(row:Transaction) -> str:
    return 'other_in' if row.credit else 'other_out'

# Normalize only the rule path. Encoder and baseline features retain their original inputs.
_REVIEW_ACTION = re.compile(
    r"\b(?:REV|RVSL|RVS|RVRSL|REVERSED|REVERSAL|REVERSING|REFUND(?:ED)?|"
    r"CHARGEBACK|VOID(?:ED)?|CANCEL(?:LED|ED|LATION)?|FAILED|DECLINED|REJECTED|"
    r"RETURNED|DISHONOU?RED|WAIV(?:ED|ER)|REJECT|NOT|UNPAID|EXEMPT|WITHOUT)\b"
)
_NET_OF_TAX = re.compile(r"\bNET OF (?:WHT|W H TAX|WITHHOLDING TAX|WITH HOLDING TAX|INCOME TAX|TAX)(?: U S(?: \d+\w*)?)?\b")
_BUNDLE = re.compile(r"\b(?:AND|PLUS|INCL|INCLUDES|INCLUDING|COMBINED|BUNDLED)\b")
_FEE = re.compile(r"\b(?:FEE|FEES|CHARGE|CHARGES)\b")
_TAX = re.compile(r"\b(?:WHT|GST|VAT|FED|SST|PST|TAX|DUTY)\b")
_BANK_FEE = re.compile(r"\b(?:BANK|ATM|CARD|TRANSFER|WITHDRAWAL|IBFT|SERVICE)\b")
# Restrict inferred spellings to interiors of purpose-bearing words. Short words,
# rails, names, substitutions, transpositions and multiple errors have no fuzzy rule.
_SPELLING_CONTEXT = frozenset("CR DR CREDIT DEBIT REF RRN TXN ONLINE VIA PKR POS POSTED MOBILE".split())
_BLOCKED = 'Conflicting or incomplete evidence: '


def _spelling_index() -> dict:
    canonicals = {phrase for phrases in PHRASES.values() for phrase in phrases}
    words = {word for phrase in canonicals for word in phrase.split()}
    changed = {}
    for phrase in canonicals:
        pieces = phrase.split()
        for i, word in enumerate(pieces):
            if len(word) < 6 or not (word.isascii() and word.isalpha()):
                continue
            missing = {word[:j] + word[j+1:] for j in range(1, len(word)-1)}
            doubled = {word[:j] + word[j] + word[j:] for j in range(len(word))}
            for near in (missing | doubled) - words - GENERIC_WORDS:
                key = tuple(pieces[:i] + [near] + pieces[i+1:])
                changed.setdefault(key, set()).add(phrase)
    return changed


_SPELLINGS = _spelling_index()
_PHRASE_LENGTHS = tuple(sorted({len(k) for k in _SPELLINGS}))


def _resolve_spelling(s: str) -> tuple[str, str|None]:
    tokens = s.split()
    matches = []
    for size in _PHRASE_LENGTHS:
        for i in range(len(tokens)-size+1):
            spellings = _SPELLINGS.get(tuple(tokens[i:i+size]))
            if spellings:
                matches.append((i, size, spellings))
    if not matches:
        return s, None
    if len(matches) != 1 or len(matches[0][2]) != 1:
        return s, _BLOCKED + 'several spelling interpretations are possible.'
    start, size, corrected = matches[0]
    phrase = next(iter(corrected))
    extras = set(tokens[:start] + tokens[start+size:])
    if extras - _SPELLING_CONTEXT:
        return s, _BLOCKED + 'a possible misspelling appears with unrecognized or additional details.'
    return ' '.join(tokens[:start]+phrase.split()+tokens[start+size:]), phrase


# Wallet apps print a zero fee on every posting ("Raast Service Fee Rs. 0"): not a fee, not a second purpose
_ZERO_FEE = re.compile(r'\b(?:SERVICE\s+)?(?:FEES?|CHARGES?)\s*:?\s*RS\.?\s*0(?:\.0+)?(?![\d.,])', re.I)
# A card payment abroad shows what the bank added on top: "Fees and Government Taxes Rs. 4,241.38"
CARD_EXTRAS = re.compile(r'\bFEES?\s+AND\s+GOVERNMENT\s+TAX(?:ES)?\s*:?\s*RS\.?\s*([\d,]+(?:\.\d+)?)', re.I)


# A shop's name, not two purposes: "Sharja cash and carry"
_SHOP_AND = re.compile(r'\bCASH\s+(?:AND|&)\s+CARRY\b', re.I)


def evidence(row:Transaction) -> tuple[str|None,str]:
    narration=_SHOP_AND.sub('CASH-N-CARRY', _ZERO_FEE.sub(' ', row.narration))
    extras=CARD_EXTRAS.search(narration)
    if extras:
        narration=CARD_EXTRAS.sub(' ', narration)
        found=evidence(replace(row, narration=narration))
        if found[0] == 'household_expense':
            return found[0], (f'Card payment. Rs {extras.group(1)} of it is bank fees and government taxes on a payment '
                              'abroad: keep the bank\'s tax certificate if you claim any of it as tax already paid.')
        return found
    if narration != row.narration:
        return evidence(replace(row, narration=narration))
    original=normalize(row.narration)
    # A reference number may include the common abbreviation "NO.". Removing that
    # pair keeps "REF NO 123" distinct from an actual "NO TAX" instruction.
    checked=re.sub(r'\b(?:REF|REFERENCE|TXN|TRACE|INSTRUMENT|CHEQUE) NO\b',' REF ',original)
    if _REVIEW_ACTION.search(checked) or re.search(r'\b(?:NO|NON|POS RETURN)\b',checked):
        return None,_BLOCKED+'reversal, negation, or uncertain posting status.'
    # "+" joining two things is a bundle; "+4416..." is a phone number in a card merchant's name
    if _BUNDLE.search(checked) or re.search(r'&|\+(?!\d)',row.narration):
        return None,_BLOCKED+'a combined narration needs the separate amounts.'
    if _FEE.search(checked) and _TAX.search(checked):
        return None,_BLOCKED+'fee and tax may be bundled.'
    s,correction=_resolve_spelling(original)
    if correction and correction.startswith(_BLOCKED):
        return None,correction
    allowed=(*((INFLOWS if row.credit else OUTFLOWS)),'own_transfer')
    # "DIVIDEND ... NET OF WHT U/S 150": the tax words say what was already taken off, not a second purpose
    s=_NET_OF_TAX.sub(' ',s)
    hits={c for c,pattern in PATTERNS.items() if pattern.search(s)}
    compatible=hits.intersection(allowed)
    if row.debit and 'tax_paid' in compatible and compatible <= {'tax_paid','cash_withdrawal'}:
        return 'tax_paid','Explicit tax token. Claimability requires separate review.'
    if row.debit and _FEE.search(s) and _BANK_FEE.search(s):
        if hits <= {'other_out','cash_withdrawal'}:
            return 'other_out','Explicit banking service charge.'
        return None,_BLOCKED+'fee and another transaction purpose occur together.'
    if len(compatible)==1:
        category=next(iter(compatible))
        paired={'gift_given':'gift_received','gift_received':'gift_given',
                'loan_received':'loan_given_or_repaid','loan_given_or_repaid':'loan_received'}
        if hits - {category,paired.get(category)}:
            return None,_BLOCKED+'several transaction purposes appear.'
        return category,(f'One spelling variant of "{correction}" in a clear description.' if correction
                         else 'Explicit transaction description.')
    if hits:
        return None,_BLOCKED+'the description conflicts with the direction or contains multiple purposes.'
    return None,'No explicit purpose found.'

def keyword(t:Transaction) -> str:
    return evidence(t)[0] or fallback(t)

def linear_model():
    return make_pipeline(TfidfVectorizer(analyzer='char',ngram_range=(2,5),min_df=2,sublinear_tf=True),
                         LogisticRegression(max_iter=250,C=5))

def linear_text(t:Transaction) -> str:
    return ('CR ' if t.credit else 'DR ')+normalize(t.narration)

def direction_mask(rows:list[Transaction]) -> np.ndarray:
    credit=np.array([t.credit>0 for t in rows],dtype=bool)
    counts=(len(INFLOWS),len(OUTFLOWS))
    return np.column_stack((np.tile(credit[:,None],(1,counts[0])),np.tile(~credit[:,None],(1,counts[1])),np.ones(len(rows),dtype=bool)))

def directed(rows:list[Transaction],probs:np.ndarray) -> np.ndarray:
    values=np.asarray(probs,dtype=np.float64)
    if values.shape!=(len(rows),len(CATEGORIES)) or not np.isfinite(values).all() or (values<0).any():
        raise ValueError('Invalid model probability matrix')
    mask=direction_mask(rows)
    values=np.where(mask,values,0.)
    total=values.sum(axis=1,keepdims=True)
    return np.divide(values,total,out=mask.astype(float)/mask.sum(axis=1,keepdims=True),where=total>0)

def linear_probabilities(model,rows):
    raw=model.predict_proba([linear_text(t) for t in rows])
    result=np.zeros((len(rows),len(CATEGORIES)))
    result[:,[CATEGORIES.index(c) for c in model.classes_]]=raw
    return result

def cnn_probabilities(model,rows):
    if isinstance(model,dict):
        from .numpy_cnn import predict
        return predict(model,rows)
    return probabilities(model,rows)

def lexical_features(s:str)->set[str]:
    """Purpose-bearing alphabetic trigrams. Generic rails and synthetic metadata are ignored."""
    return {word[i:i+3] for word in normalize(s).split() if word not in GENERIC_WORDS for i in range(len(word)-2)}

def load_policy(folder:Path)->dict:
    with (Path(folder)/'review_policy.json').open(encoding='utf-8') as stream:
        result=json.load(stream)
    if result.get('schema')!=1:
        raise ValueError('Unsupported review policy')
    # Existing 0.2 development builds predate the explicit backend field.
    if 'backend' not in result:
        result['backend']='torch' if (Path(folder)/'classifier.pt').is_file() else 'numpy'
    if result['backend'] not in ('torch', 'numpy'):
        raise ValueError('Unsupported classifier backend')
    result['vocabulary']=frozenset(result['vocabulary'])
    return result

def suggest(t:Transaction,raw_probabilities,policy:dict)->dict:
    raw=np.asarray(raw_probabilities,dtype=float)
    scores=directed([t],raw[None,:])[0]
    compatible_mass=float(raw[direction_mask([t])[0]].sum())
    ranked=np.argsort(-scores,kind='stable')
    first,second=(CATEGORIES[k] for k in ranked[:2])
    conf=float(scores[ranked[0]])
    explicit,reason=evidence(t)
    proposal=explicit or first
    review=True
    source='rule' if explicit else 'model'
    if reason.startswith(_BLOCKED):
        review=True
    elif proposal in CONSEQUENTIAL:
        reason='Confirm ownership, counterparty purpose or supporting documents.'
    elif explicit:
        review=False
    else:
        features=lexical_features(t.narration)
        supported=len(features & policy['vocabulary'])/len(features) if features else 0.
        margin=float(scores[ranked[0]]-scores[ranked[1]])
        threshold=policy['min_probability']
        if proposal in ('other_in','other_out') or not features or supported<0.75:
            reason='The posting gives insufficient evidence of its economic purpose.'
        elif threshold is not None and conf>=threshold and margin>=0.25 and compatible_mass>=0.5:
            review=False
            reason='Direction-compatible CNN suggestion meets validation cutoff.'
        else:
            reason='CNN suggestion falls outside the automatic acceptance criteria.'
    category=fallback(t) if review else proposal
    return dict(category=category,suggested_category=proposal,alternative=second if second!=proposal else first,
                confidence=conf if explicit is None else float(scores[CATEGORIES.index(proposal)]),
                source=source,review_required=review,reason=reason)

def fit_policy(train_rows,val_rows,truth,raw_probs):
    vocab=frozenset().union(*(lexical_features(t.narration) for t in train_rows))
    policy=dict(schema=1,vocabulary=vocab,min_probability=None)
    validations=[]
    for threshold in (.60,.65,.70,.75,.80,.85,.90,.95):
        trial=dict(policy,min_probability=threshold)
        selected=[(s['category'],label) for t,p,label in zip(val_rows,raw_probs,truth)
                  if (s:=suggest(t,p,trial))['source']=='model' and not s['review_required']]
        correct=sum(a==b for a,b in selected)
        validations.append(dict(cutoff=threshold,accepted=len(selected),correct=correct))
        if len(selected)>=30 and correct/len(selected)>=.95:
            policy['min_probability']=threshold
            break
    policy['calibration_evidence']=validations
    return policy

def encode(rows: list[Transaction]):
    chars=np.zeros((len(rows),96),dtype=np.int64)
    numeric=[]
    for i,t in enumerate(rows):
        s=normalize(t.narration)[:96]
        chars[i,:len(s)]=[ord(c)-30 if 32<=ord(c)<=126 else 1 for c in s]
        day=date.fromisoformat(t.date)
        amount=abs(t.cash)/100
        numeric.append([math.log1p(amount)/15,float(bool(t.credit)),float(t.cash%10000==0),day.day/31,day.month/12])
    return chars,np.asarray(numeric,dtype=np.float32).reshape(-1,5)

def network():
    import torch
    from torch import nn
    class NarrationCNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.embedding=nn.Embedding(98,16,padding_idx=0)
            self.conv=nn.Conv1d(16,48,4)
            self.head=nn.Linear(53,len(CATEGORIES))
        def forward(self,chars,numeric):
            x=self.embedding(chars).transpose(1,2)
            pooled=torch.relu(self.conv(x)).amax(dim=2)
            return self.head(torch.cat([pooled,numeric],dim=1))
    return NarrationCNN()

def train(rows,labels,val_rows,val_labels,seed:int):
    import torch
    torch.manual_seed(seed)
    torch.set_num_threads(2)
    model=network()
    x,n=map(torch.from_numpy,encode(rows))
    vx,vn=map(torch.from_numpy,encode(val_rows))
    y=torch.tensor([CATEGORIES.index(c) for c in labels])
    opt=torch.optim.AdamW(model.parameters(),lr=.003)
    best=-1
    state={}
    for _ in range(14):
        model.train()
        for idx in torch.randperm(len(rows)).split(96):
            opt.zero_grad()
            loss=torch.nn.functional.cross_entropy(model(x[idx],n[idx]),y[idx])
            loss.backward()
            opt.step()
        with torch.no_grad():
            preds=model.eval()(vx,vn).argmax(1).tolist()
        acc=sum(CATEGORIES[k]==v for k,v in zip(preds,val_labels))/len(val_labels)
        if acc>best:
            best=acc
            state={k:v.detach().clone() for k,v in model.state_dict().items()}
    model.load_state_dict(state)
    return model.eval()

def probabilities(model,rows):
    import torch
    with torch.no_grad():
        x,n=map(torch.from_numpy,encode(rows))
        return torch.softmax(model(x,n),dim=1).numpy()

def export_and_check(model,rows,folder):
    import torch,onnxruntime
    folder.mkdir(exist_ok=True)
    pt=folder/'classifier.pt'
    onnx=folder/'classifier.onnx'
    torch.save(model.state_dict(),pt)
    chars,num=encode(rows[:100])
    if len(chars)!=100:
        raise ValueError('Need 100 parity examples')
    inputs=tuple(map(torch.from_numpy,(chars,num)))
    torch.onnx.export(model,inputs,onnx,input_names=['chars','numeric'],output_names=['logits'],
                      dynamic_axes={name:{0:'batch'} for name in ('chars','numeric','logits')},opset_version=17,dynamo=False)
    actual=onnxruntime.InferenceSession(str(onnx),providers=['CPUExecutionProvider']).run(None,{'chars':chars,'numeric':num})[0]
    with torch.no_grad():
        expected=model(*inputs).numpy()
    np.testing.assert_allclose(actual,expected,atol=1e-5,rtol=1e-5)
    return dict(max_error=float(np.max(np.abs(actual-expected))),examples=len(chars),pt_bytes=pt.stat().st_size,onnx_bytes=onnx.stat().st_size)


# ---- Version 0.4: keyword rules first, then SAHARA's Qwen server (ai_suggest.py) instead of the CNN ----
AI_AUTO_ACCEPT = 0.90  # an AI suggestion is applied without review only at or above this confidence


def choose_transaction_category(t: Transaction, ai: dict | None) -> dict:
    """Category decision for one posting from the keyword evidence and an optional checked AI suggestion.

    Same contract as suggest(): category, suggested_category, alternative, confidence, source, review_required,
    reason. Consequential categories always need confirmation; vague 'other' categories are never auto-applied.
    """
    explicit, reason = evidence(t)
    blocked = reason.startswith(_BLOCKED)
    ai_cat = ai['category'] if ai else None
    ai_alt = (ai or {}).get('alternative')
    if explicit:
        proposal, source, conf = explicit, 'rule', 1.0
        alternative = ai_cat if ai_cat and ai_cat != explicit else ai_alt
    elif ai:
        proposal, source, conf = ai_cat, 'ai', ai['confidence']
        alternative = ai_alt
    else:
        proposal, source, conf = fallback(t), 'rule', 0.0
        alternative = None
    if blocked:
        review = True
    elif proposal in CONSEQUENTIAL:
        review, reason = True, 'Confirm ownership, counterparty purpose or supporting documents.'
    elif explicit:
        review = False
    elif not ai:
        review, reason = True, 'No explicit purpose found and no AI suggestion available.'
    elif proposal in ('other_in', 'other_out'):
        review, reason = True, 'The posting gives insufficient evidence of its economic purpose.'
    elif conf >= AI_AUTO_ACCEPT:
        review, reason = False, f'AI suggestion with confidence {conf:.2f}.'
    else:
        review, reason = True, f'AI suggestion with confidence {conf:.2f} needs confirmation.'
    options = [dict(category=c) for c in dict.fromkeys(x for x in (proposal, alternative) if x)]
    return dict(category=fallback(t) if review else proposal, suggested_category=proposal,
                alternative=alternative or proposal, confidence=conf, source=source,
                review_required=review, reason=reason, review_options=options)
