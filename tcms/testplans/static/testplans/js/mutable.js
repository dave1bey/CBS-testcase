import { testPlanAutoComplete } from '../../../../static/js/jsonrpc'
import { initCbeTestTypeControls, populateVersion } from '../../../../static/js/utils'

const planCache = {}

if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initCbeTestTypeControls)
    } else {
        initCbeTestTypeControls()
    }
}

/*
    Used in mutable.html and clone.html
*/
export function pageTestplansMutableReadyHandler () {
    initCbeTestTypeControls()
    const codeInput = document.getElementById('id_plan_code')
    const codeHint = document.getElementById('cbe-plan-id-hint')
    if (codeInput && codeInput.dataset.isEditing !== '1' && codeInput.dataset.nextPlanCodeUrl) {
        fetch(codeInput.dataset.nextPlanCodeUrl, { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : null })
            .then(function (data) {
                if (data && data.next_plan_code) {
                    codeInput.value = data.next_plan_code
                }
                if (codeHint && data && data.prefix) {
                    codeHint.textContent = `Prefix ${data.prefix} — Auto-generated unique CBE Test Plan ID.`
                }
            })
            .catch(function () {})
    }

    const productEl = document.getElementById('id_product')
    const versionEl = document.getElementById('id_version')

    if (versionEl && $('#id_version').find('option').length === 0) {
        populateVersion('#id_product', '#id_version', '#add_id_version', '#add_id_build')
    }

    $('#add_id_product').click(function () {
        return showRelatedObjectPopup(this)
    })

    $('#add_id_version').click(function () {
        return showRelatedObjectPopup(this)
    })

    if (productEl) {
        productEl.onchange = function () {
            $('#id_product').selectpicker('refresh')
            populateVersion('#id_product', '#id_version', '#add_id_version', '#add_id_build')
        }
    }

    if (versionEl) {
        versionEl.onchange = function () {
            $('#id_version').selectpicker('refresh')
        }
    }

    if ($('#input-select-parent').length) {
        // autocomplete for Parent ID
        testPlanAutoComplete('#input-select-parent', planCache)

        // NOTE: keydown() instead of keyup() to prevent submitting the form
        $('#input-select-parent').keydown(function (event) {
            if (event.keyCode === 13) {
                const planName = this.value
                const plan = planCache[planName]

                // empty value + Enter clears the existing selection
                const planId = plan !== undefined ? plan.id : null

                $('#id_parent').val(planId)
                $('.js-parent-id-value').text(planId)

                event.preventDefault()
                return false
            };
        })

        // override the default inline-block style
        $('span.twitter-typeahead').css('display', 'block')
    }
}
