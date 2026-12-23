// The link in the email carries its token after #, which browsers never send to a server or put in a Referer.  This
// moves it into the form, and out of the address bar and the history.  After a refusal the form has it already.

const field = document.getElementById('token');
const token = new URLSearchParams(location.hash.slice(1)).get('token');

if (field && token) {
    field.value = token;
    history.replaceState(null, '', location.pathname);
} else if (field && !field.value) {
    document.getElementById('no-token').hidden = false;
    document.getElementById('reset-form').hidden = true;
}
