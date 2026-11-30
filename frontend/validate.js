export function validate(form, url){
    if (!(form instanceof HTMLFormElement)) {
        console.error("Invalid form element provided.");
        return;
    }

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
            const formData = new FormData(form);
            const response = await fetch(url, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(Object.fromEntries(formData.entries())),
            });

            const responseBody = await response.json().catch(() => null);
            if (!response.ok) {
                const detail = responseBody?.detail;
                const message = typeof detail === 'string'
                    ? detail
                    : detail
                        ? JSON.stringify(detail)
                        : `HTTP error status ${response.status}`;
                throw new Error(message);
            }

            console.log("Server response:", responseBody);
        } catch (error) {
            console.error("Request failed:", error);
        }
    });
}