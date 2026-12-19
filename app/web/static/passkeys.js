// Passkeys on the sign-in and account pages, through the browser's own WebAuthn functions.  A browser without them
// keeps the buttons hidden, and the password still works.

const supported = (typeof PublicKeyCredential !== 'undefined') && ('parseRequestOptionsFromJSON' in PublicKeyCredential);

const problem = document.getElementById('passkey-problem');

const say = (message) => {
    problem.textContent = message;
    problem.hidden = !message;
};

const post = async (path, body) => {
    const response = await fetch(path, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body ?? {}),
    });
    if (response.redirected) {                          // to the sign-in page: the session has ended
        location.assign(response.url);
        return new Promise(() => {});
    }
    const answer = await response.json();
    if (!response.ok) {
        throw new Error((typeof answer.detail === 'string') ? answer.detail : 'Something went wrong.');
    }
    return answer;
};

// The user closing the browser's prompt is not an error, nor is the button's prompt replacing the autofill's.
const orGivenUp = async (prompt) => {
    try {
        return await prompt;
    } catch (error) {
        if (['NotAllowedError', 'AbortError'].includes(error.name)) {
            return null;
        }
        throw error;
    }
};

const run = (action) => async (event) => {
    event?.preventDefault();
    say('');
    try {
        await action(event);
    } catch (error) {
        say((error.name === 'InvalidStateError') ? 'This device has a passkey for you already.' : error.message);
    }
};

const signInButton = document.getElementById('passkey-sign-in');
let waiting = new AbortController();

const signIn = (mediation) => run(async () => {
    waiting.abort();
    waiting = new AbortController();
    const {signal} = waiting;
    const {challenge_id, options} = await post('/sign-in/passkey/options');
    const credential = await orGivenUp(navigator.credentials.get({
        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options), mediation, signal,
    }));
    if (credential) {
        const query = new URLSearchParams({next: signInButton.dataset.next});
        const {next} = await post(`/sign-in/passkey?${query}`, {challenge_id, credential: credential.toJSON()});
        location.assign(next);
    }
});

const add = run(async ({target}) => {
    const fields = new FormData(target);
    const {challenge_id, options} = await post('/account/passkeys/options', {
        current_password: fields.get('current_password'),
    });
    const credential = await orGivenUp(navigator.credentials.create({
        publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
    }));
    if (credential) {
        const {next} = await post('/account/passkeys', {
            challenge_id, name: fields.get('name'), credential: credential.toJSON(),
        });
        location.assign(next);
    }
});

if (supported) {
    const addForm = document.getElementById('passkey-add');
    if (addForm) {
        addForm.hidden = false;
        addForm.addEventListener('submit', add);
    }
    if (signInButton) {
        signInButton.hidden = false;
        signInButton.addEventListener('click', signIn());
        // Offer passkeys among the username's suggestions as well.
        if (await PublicKeyCredential.isConditionalMediationAvailable?.()) {
            await signIn('conditional')();
        }
    }
}
