from __future__ import annotations

from itests.framework.test_case import BaseIntegrationTestCase


class StackHealthIntegrationTests(BaseIntegrationTestCase):
    def test_all_containers_running_with_expected_images(self) -> None:
        expected_images = self.configuration.expected_service_images
        statuses = self.stack.inspect_services()

        for service_name, expected_image in expected_images.items():
            service_status = statuses.get(service_name)
            self.assertIsNotNone(
                service_status,
                f"Service '{service_name}' missing from Docker Compose status.",
            )
            assert service_status is not None
            self.assertEqual(
                service_status.state,
                "running",
                f"Service '{service_name}' state is '{service_status.state}'.",
            )
            self.assertEqual(
                service_status.image,
                expected_image,
                f"Service '{service_name}' image mismatch.",
            )
