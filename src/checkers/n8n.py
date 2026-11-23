from .base import KubernetesChecker
from .utils import print_error

# Instance AI components deployed alongside n8n in the same namespace. Each is
# its own manifest (n8n/manifests/n8n-<instance>.yaml), so it's tracked as an
# n8n instance; the current version is the running image tag.
SANDBOX_INSTANCE = "sandbox-prod"
SEARXNG_INSTANCE = "searxng-prod"

_SANDBOX_VERSION = r"(\d+\.\d+\.\d+)"
# SearXNG publishes date-plus-commit tags (2026.11.21-c6ee3e9fd). The full tag
# is the version: the commit suffix is what makes it a pullable image, and
# several builds can share one date.
SEARXNG_TAG = r"(\d{4}\.\d{1,2}\.\d{1,2}-[0-9a-f]+)"


def get_n8n_version_kubectl(instance, context=None, namespace=None):
    if instance == SANDBOX_INSTANCE:
        return _get_sandbox_version(instance, context=context, namespace=namespace)
    if instance == SEARXNG_INSTANCE:
        checker = KubernetesChecker(instance, namespace=namespace or "n8n", context=context)
        return checker.get_running_image_version("searxng/searxng", SEARXNG_TAG)

    checker = KubernetesChecker(instance, namespace=namespace or "n8n", context=context)

    # exact: the namespace also holds sandbox-*/searxng pods and the
    # n8n-sandbox-certs job pod
    pod_name = checker.find_pod("n8n", exact=True)
    if not pod_name:
        return None

    output = checker.exec_pod_command(pod_name, "n8n --version")
    if output:
        return checker.get_version_from_command_output(output, r"(\d+\.\d+\.\d+)")


def _get_sandbox_version(instance, context=None, namespace=None):
    # The sandbox API and runner ship as one release and are only supported on
    # matching versions, so a mismatch is reported instead of picking one.
    checker = KubernetesChecker(instance, namespace=namespace or "n8n", context=context)
    api = checker.get_running_image_version("n8n-sandbox-service-api", _SANDBOX_VERSION)
    runner = checker.get_running_image_version("n8n-sandbox-service-runner-dind", _SANDBOX_VERSION)
    if not api or not runner:
        return None
    if api != runner:
        print_error(instance, f"sandbox API ({api}) and runner ({runner}) versions differ")
        return None
    return api
