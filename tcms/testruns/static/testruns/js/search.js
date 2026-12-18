import { initializeDateTimePicker } from '../../../../static/js/datetime_picker'
import { dataTableJsonRPC, jsonRPC } from '../../../../static/js/jsonrpc'
import { exportButtons } from '../../../../static/js/datatables_common'
import {
    arrayToDict, escapeHTML,
    updateParamsToSearchTags,
    updateVersionSelectFromProduct, updateBuildSelectFromVersion
} from '../../../../static/js/utils'

function preProcessData (data, callbackF) {
    const runIds = []
    const productIds = []
    data.forEach(function (element) {
        runIds.push(element.id)
        productIds.push(element.build__version__product)
    })

    // get tags for all objects
    const tagsPerRun = {}
    jsonRPC('Tag.filter', { run__in: runIds }, function (tags) {
        tags.forEach(function (element) {
            if (tagsPerRun[element.run] === undefined) {
                tagsPerRun[element.run] = []
            }

            // push only if unique
            if (tagsPerRun[element.run].indexOf(element.name) === -1) {
                tagsPerRun[element.run].push(element.name)
            }
        })

        jsonRPC('Product.filter', { pk__in: productIds }, function (products) {
            products = arrayToDict(products)

            // augment data set with additional info
            data.forEach(function (element) {
                if (element.id in tagsPerRun) {
                    element.tag = tagsPerRun[element.id]
                } else {
                    element.tag = []
                }
                element.product_name = products[element.build__version__product].name
            })

            callbackF({ data }) // renders everything
        })
    })
}

export function pageTestrunsSearchReadyHandler () {
    initializeDateTimePicker('#id_before_start_date')
    initializeDateTimePicker('#id_after_start_date')
    initializeDateTimePicker('#id_before_stop_date')
    initializeDateTimePicker('#id_after_stop_date')
    initializeDateTimePicker('#id_before_planned_start')
    initializeDateTimePicker('#id_after_planned_start')
    initializeDateTimePicker('#id_before_planned_stop')
    initializeDateTimePicker('#id_after_planned_stop')

    const table = $('#resultsTable').DataTable({
        pageLength: $('#navbar').data('defaultpagesize'),
        ajax: function (data, callbackF, settings) {
            const params = {}

            if ($('#id_run_code').val()) {
                params.run_id_search = $('#id_run_code').val()
            }

            if ($('#id_summary').val()) {
                params.summary__icontains = $('#id_summary').val()
            }

            if ($('#id_execution_phase').val()) {
                params.execution_phase_filter = $('#id_execution_phase').val()
            }

            if ($('#id_test_type').val()) {
                params.test_type_filter = $('#id_test_type').val()
            }

            if ($('#id_category').val()) {
                params.category_name = $('#id_category').val()
            }

            if ($('#id_department').val()) {
                params.department_filter = $('#id_department').val()
            }

            if ($('#id_after_start_date').val()) {
                params.start_date__gte = $('#id_after_start_date').data('DateTimePicker').date().format('YYYY-MM-DD 00:00:00')
            }

            if ($('#id_before_start_date').val()) {
                params.start_date__lte = $('#id_before_start_date').data('DateTimePicker').date().format('YYYY-MM-DD 23:59:59')
            }

            if ($('#id_after_stop_date').val()) {
                params.stop_date__gte = $('#id_after_stop_date').data('DateTimePicker').date().format('YYYY-MM-DD 00:00:00')
            }

            if ($('#id_before_stop_date').val()) {
                params.stop_date__lte = $('#id_before_stop_date').data('DateTimePicker').date().format('YYYY-MM-DD 23:59:59')
            }

            if ($('#id_after_planned_start').val()) {
                params.planned_start__gte = $('#id_after_planned_start').data('DateTimePicker').date().format('YYYY-MM-DD 00:00:00')
            }

            if ($('#id_before_planned_start').val()) {
                params.planned_start__lte = $('#id_before_planned_start').data('DateTimePicker').date().format('YYYY-MM-DD 23:59:59')
            }

            if ($('#id_after_planned_stop').val()) {
                params.planned_stop__gte = $('#id_after_planned_stop').data('DateTimePicker').date().format('YYYY-MM-DD 00:00:00')
            }

            if ($('#id_before_planned_stop').val()) {
                params.planned_stop__lte = $('#id_before_planned_stop').data('DateTimePicker').date().format('YYYY-MM-DD 23:59:59')
            }

            if ($('#id_plan').val()) {
                params.plan_search = $('#id_plan').val()
            }

            if ($('#id_product').val()) {
                params.build__version__product = $('#id_product').val()
            };

            if ($('#id_version').val()) {
                params.build__version = $('#id_version').val()
            };

            if ($('#id_build').val()) {
                params.build = $('#id_build').val()
            };

            if ($('#id_manager').val()) {
                params.manager__username__startswith = $('#id_manager').val()
            };

            if ($('#id_default_tester').val()) {
                params.tester_search = $('#id_default_tester').val()
            };

            if ($('#id_approved_by').val()) {
                params.approved_person_search = $('#id_approved_by').val()
            };

            updateParamsToSearchTags('#id_tag', params)

            params.stop_date__isnull = $('#id_running').is(':checked')

            dataTableJsonRPC('TestRun.filter', params, callbackF, preProcessData)
        },
        columns: [
            {
                data: null,
                render: function (data) {
                    const code = data.run_code || ('TR-' + data.id)
                    return '<a href="/runs/' + data.id + '/"><span class="cts-code-chip">' + escapeHTML(code) + '</span></a>'
                }
            },
            {
                data: null,
                render: function (data) {
                    let result = '<a href="/runs/' + data.id + '/">' + escapeHTML(data.summary) + '</a>'
                    if (data.stop_date) {
                        result += '<p class="help-block">' + escapeHTML(data.stop_date) + '</p>'
                    }
                    return result
                }
            },
            {
                data: null,
                render: function (data) {
                    return escapeHTML(data.test_type_display || data.test_type || 'Functional')
                }
            },
            {
                data: null,
                render: function (data) {
                    return '<span class="label label-info">' + escapeHTML(data.execution_phase || 'UAT 1') + '</span>'
                }
            },
            {
                data: null,
                render: function (data) {
                    const planCode = data.plan__plan_code || ('TP-' + data.plan)
                    return '<a href="/plan/' + data.plan + '/">' + escapeHTML(planCode) + ': ' + escapeHTML(data.plan__name) + '</a>'
                }
            },
            {
                data: null,
                render: function (data) {
                    return escapeHTML(data.categories_display || '-')
                }
            },
            { data: 'product_name' },
            {
                data: null,
                render: function (data) {
                    return escapeHTML(data.default_tester__username || '-')
                }
            },
            {
                data: null,
                render: function (data) {
                    return escapeHTML(data.approved_by__username || 'Pending')
                }
            },
            { data: 'start_date' },
            { data: 'stop_date' },
            { data: 'manager__username' },
            { data: 'tag' }
        ],
        dom: 'Biptip',
        buttons: exportButtons,
        language: {
            info: $('#main-element').data('trans-x-records-found'),
            infoEmpty: $('#main-element').data('trans-no-records-found'),
            loadingRecords: '<div class="spinner spinner-lg"></div>',
            processing: '<div class="spinner spinner-lg"></div>',
            thousands: '',
            zeroRecords: $('#main-element').data('trans-no-records-found')
        },
        order: [[0, 'asc']]
    })

    $('#btn_search').click(function () {
        table.ajax.reload()
        return false // so we don't actually send the form
    })

    $('#id_product').change(function () {
        updateVersionSelectFromProduct('#id_product', '#id_version')
    })

    $('#id_version').change(function () {
        updateBuildSelectFromVersion(true)
    })
}
