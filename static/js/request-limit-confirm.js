// UI-B51 over-limit confirmation dialog
// (templates/components/limit_confirmation_dialog.html).
//
// window.confirmLimitExcess(confirmation) opens it with the figures of
// app.request_limit_assessment ({lines, fingerprint, stale}) and resolves
// true (Confirmar) or false (Cancelar, Escape, backdrop). Cancelling changes
// nothing on the page underneath: the caller's form keeps every typed value
// and attachment. While it is open, Escape never reaches the page underneath
// (the Requisições modal closes itself on Escape).
//
// Student forms opt in with data-limit-check="<preflight url>": the submit is
// held after direct-upload.js accepted it, the preflight assesses the typed
// values, and only an exceeding request asks. Confirmar asks the preflight
// again (figures may have changed meanwhile) and submits with the
// fingerprint in the confirmacao_limite field; the server recomputes and
// refuses a missing or stale confirmation. When the preflight cannot answer,
// the submit goes on and the server, which always assesses, decides; a
// refusal comes back as a re-rendered form whose dialog only records the
// confirmation (the student re-attaches and sends).
(function(){
  'use strict';

  var FIELD = 'confirmacao_limite';
  var pending = null;

  function dialog(){ return document.getElementById('limit-confirmation-dialog'); }

  function hours(value){
    var n = Number(value) || 0;
    return n.toLocaleString('pt-BR', { maximumFractionDigits: 2 }) + ' h';
  }

  function el(tag, cls, text){
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function figure(list, label, value, cls){
    var item = el('div', cls || '');
    item.appendChild(el('dt', null, label));
    item.appendChild(el('dd', null, value));
    list.appendChild(item);
  }

  function render(overlay, confirmation){
    var admin = overlay.getAttribute('data-limit-actor') === 'admin';
    var box = overlay.querySelector('[data-limit-lines]');
    box.textContent = '';
    (confirmation.lines || []).forEach(function(line){
      var block = el('section', 'limit-line' + (line.exceeded ? ' is-exceeded' : ''));
      var title = el('h4');
      var name = line.kind === 'semestral'
        ? 'Limite semestral' + (line.semester_label ? ' (' + line.semester_label + ')' : '')
        : 'Limite total';
      title.appendChild(el('span', null, name));
      title.appendChild(el('span', 'limit-line-value', hours(line.limit)));
      block.appendChild(title);
      var list = el('dl', 'limit-figures');
      figure(list, 'Já aprovadas', hours(line.approved));
      figure(list, 'Solicitadas', hours(line.requested));
      if (admin) figure(list, 'A deferir', hours(line.proposed));
      figure(list, 'Total projetado', hours(line.projected));
      figure(list, 'Excedente', hours(line.excess), 'limit-figure-excess');
      block.appendChild(list);
      box.appendChild(block);
    });
    var stale = !!confirmation.stale;
    overlay.querySelector('[data-limit-text="first"]').hidden = stale;
    overlay.querySelector('[data-limit-text="stale"]').hidden = !stale;
  }

  function finish(choice){
    var overlay = dialog();
    if (!overlay || !pending) return;
    var current = pending;
    pending = null;
    overlay.hidden = true;
    window.removeEventListener('keydown', onKeydown, true);
    if (current.returnFocus && current.returnFocus.focus) current.returnFocus.focus();
    current.resolve(choice === 'confirm');
  }

  function onKeydown(event){
    if (event.key !== 'Escape' || !pending) return;
    event.preventDefault();
    event.stopPropagation();
    finish(null);
  }

  document.addEventListener('click', function(event){
    var overlay = dialog();
    if (!overlay || overlay.hidden || !pending) return;
    if (event.target === overlay){ finish(null); return; }
    var button = event.target.closest('#limit-confirmation-dialog [data-limit-choice]');
    if (button) finish(button.getAttribute('data-limit-choice'));
  });

  window.confirmLimitExcess = function(confirmation){
    var overlay = dialog();
    if (!overlay || !confirmation) return Promise.resolve(false);
    if (pending) finish(null);
    render(overlay, confirmation);
    return new Promise(function(resolve){
      pending = { resolve: resolve, returnFocus: document.activeElement };
      overlay.hidden = false;
      if (window.lucide && window.lucide.createIcons) window.lucide.createIcons();
      window.addEventListener('keydown', onKeydown, true);
      var cancel = overlay.querySelector('[data-limit-choice="cancel"]');
      if (cancel) cancel.focus();
    });
  };

  // ---- Student forms ------------------------------------------------------

  // What the submit will carry: a disabled field (no activity chosen yet) is
  // not sent, so the preflight never assesses a value the POST would lack.
  function value(form, name){
    var sent = new FormData(form).get(name);
    return sent == null ? '' : String(sent).trim();
  }

  function valuesKey(form){
    return [value(form, 'atividade_versao_id'), value(form, 'data_evento'),
            value(form, 'horas_solicitadas'), form.getAttribute('data-limit-request') || ''].join('|');
  }

  function confirmationField(form){
    var field = form.querySelector('input[name="' + FIELD + '"]');
    if (!field){
      field = document.createElement('input');
      field.type = 'hidden';
      field.name = FIELD;
      form.appendChild(field);
    }
    return field;
  }

  function preflight(form){
    var body = {
      atividade_versao_id: value(form, 'atividade_versao_id'),
      data_evento: value(form, 'data_evento'),
      horas_solicitadas: value(form, 'horas_solicitadas'),
      requisicao_id: form.getAttribute('data-limit-request') || ''
    };
    var headers = { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' };
    var token = (window.getCsrfToken && window.getCsrfToken()) ||
      (document.querySelector('meta[name="csrf-token"]') || { getAttribute: function(){ return ''; } }).getAttribute('content');
    if (token) headers['X-CSRFToken'] = token;
    return fetch(form.getAttribute('data-limit-check'), {
      method: 'POST', headers: headers, body: JSON.stringify(body), credentials: 'same-origin'
    }).then(function(res){
      if (!res.ok) throw new Error('preflight');
      return res.json();
    });
  }

  function release(form, submitter, fingerprint){
    confirmationField(form).value = fingerprint || '';
    form.__limitPassKey = valuesKey(form);
    if (typeof form.requestSubmit === 'function') form.requestSubmit(submitter || undefined);
    else form.submit();
  }

  function ask(form, submitter, assessment, stale){
    var shown = { lines: assessment.lines, fingerprint: assessment.fingerprint, stale: !!stale };
    return window.confirmLimitExcess(shown).then(function(confirmed){
      if (!confirmed) return;
      // Confirmar: the figures may have changed while the dialog was open.
      return preflight(form).then(function(fresh){
        if (fresh.exceeded && fresh.fingerprint !== assessment.fingerprint) return ask(form, submitter, fresh, true);
        release(form, submitter, fresh.exceeded ? fresh.fingerprint : '');
      }, function(){ release(form, submitter, assessment.fingerprint); });
    });
  }

  function onSubmit(event){
    var form = event.currentTarget;
    if (event.defaultPrevented) return;
    if (form.__limitPassKey && form.__limitPassKey === valuesKey(form)) return;
    form.__limitPassKey = null;
    event.preventDefault();
    if (event.stopImmediatePropagation) event.stopImmediatePropagation();
    var submitter = event.submitter || null;
    preflight(form).then(function(assessment){
      if (!assessment.exceeded){ release(form, submitter, ''); return; }
      return ask(form, submitter, assessment, false);
    }, function(){
      // No answer: the server assesses the submit itself and, over a limit,
      // shows this dialog again with the form as typed.
      release(form, submitter, confirmationField(form).value);
    });
  }

  function init(){
    Array.prototype.forEach.call(document.querySelectorAll('form[data-limit-check]'), function(form){
      if (form.__limitConfirm) return;
      form.__limitConfirm = true;
      // Registered after direct-upload.js: a form with an unfinished upload is
      // held there first and never reaches the preflight.
      form.addEventListener('submit', onSubmit);
    });
    // A server-side refusal (missing or stale confirmation) re-renders the
    // form with the current figures: show them at once.
    var data = document.getElementById('limit-confirmation-json');
    if (!data) return;
    var confirmation;
    try { confirmation = JSON.parse(data.textContent || 'null'); } catch (_e) { confirmation = null; }
    var target = document.querySelector('form[data-limit-check], form[data-limit-confirm]');
    if (!confirmation || !target) return;
    if (target.hasAttribute('data-limit-check')){
      // The re-rendered form starts without the attachments (UI-B27: a page
      // never restores picked files). Confirmar here only records the
      // confirmation; the student attaches the files again and sends with
      // Enviar -- nothing is sent without what they can see on the page.
      var overlay = dialog();
      var confirm = overlay && overlay.querySelector('[data-limit-choice="confirm"]');
      var label = confirm ? confirm.textContent : '';
      if (confirm) confirm.textContent = 'Confirmar';
      window.confirmLimitExcess(confirmation).then(function(confirmed){
        if (confirm) confirm.textContent = label;
        if (!confirmed) return;
        confirmationField(target).value = confirmation.fingerprint;
        target.__limitPassKey = valuesKey(target);
      });
      return;
    }
    window.confirmLimitExcess(confirmation).then(function(confirmed){
      if (!confirmed) return;
      confirmationField(target).value = confirmation.fingerprint;
      target.dispatchEvent(new CustomEvent('limit-confirmed', { detail: confirmation }));
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
