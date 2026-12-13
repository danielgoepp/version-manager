from .base import KubernetesChecker


def get_hermes_version(instance, context=None, namespace=None):
    # Read the running image tag (e.g. nousresearch/hermes-agent:v1.0.3 -> 1.0.3).
    checker = KubernetesChecker(instance, namespace=namespace or "hermes", context=context)
    return checker.get_running_image_version("nousresearch/hermes-agent")
