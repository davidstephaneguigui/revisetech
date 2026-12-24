document.addEventListener('DOMContentLoaded', function () {
    const form = document.querySelector('form[data-autosave-url]');
    const url = form?.dataset.autosaveUrl;
    const fields = [
        'tags',
        'objectives',
        'modalities',
        'credits',
        'points',
        'challenge_level3_points',
    ]
        .map((name) => document.getElementById(`id_${name}`))
        .filter(Boolean);
    const status = document.getElementById('sequence-autosave-status');

    if (!form || !url || fields.length === 0) {
        return;
    }

    const tokenInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
    const csrfToken = tokenInput ? tokenInput.value : '';
    let timer = null;
    let dirty = false;
    let saving = false;

    function setStatus(message, isError = false) {
        if (!status) {
            return;
        }
        status.textContent = message;
        status.classList.toggle('text-danger', isError);
    }

    function buildParams() {
        const params = new URLSearchParams();
        params.set('csrfmiddlewaretoken', csrfToken);
        fields.forEach((field) => params.set(field.name, field.value));
        return params;
    }

    function schedule() {
        clearTimeout(timer);
        timer = setTimeout(save, 800);
    }

    function save() {
        if (saving) {
            schedule();
            return;
        }
        if (!dirty) {
            return;
        }
        dirty = false;
        saving = true;
        setStatus('Enregistrement…');

        fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/x-www-form-urlencoded',
                'X-CSRFToken': csrfToken,
            },
            body: buildParams(),
            credentials: 'same-origin',
        })
            .then((response) => {
                if (!response.ok) {
                    throw new Error(`HTTP ${response.status}`);
                }
                setStatus('Enregistré');
            })
            .catch(() => setStatus("Échec de l'enregistrement", true))
            .finally(() => {
                saving = false;
                if (dirty) {
                    schedule();
                }
            });
    }

    fields.forEach((field) => {
        field.addEventListener('input', () => {
            dirty = true;
            setStatus('Modifications non enregistrées');
            schedule();
        });
    });

    window.addEventListener('pagehide', () => {
        if (!dirty || !navigator.sendBeacon) {
            return;
        }
        const data = new FormData();
        data.append('csrfmiddlewaretoken', csrfToken);
        fields.forEach((field) => data.append(field.name, field.value));
        navigator.sendBeacon(url, data);
        dirty = false;
    });
});