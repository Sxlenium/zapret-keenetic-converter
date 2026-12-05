import unittest

from zapret_keenetic.comparison import compare_configs


class ComparisonSummaryTest(unittest.TestCase):
    def test_selected_package_is_the_destination(self):
        old = '# Source profile: general (ALT11).bat\nARGS="--blob=stun2:0x0102\n--blob=shared:0x0102"'
        new = '# Source profile: general (ALT4).bat\nARGS="--blob=shared:0x0201\n--blob=stun:0x00\n--ipcache-hostname=1"'
        result = compare_configs(old, new)
        self.assertEqual(result.summary, (
            "Добавлено", "• Шаблон stun — 1 байт", "• Запоминание имён сайтов — включено",
            "Убрано", "• Шаблон stun2 — 2 байта",
            "Изменено", "• Шаблон shared — другое содержимое (2 байта)",
        ))
        self.assertIn("0x0201", result.diff)

    def test_reordered_template_is_not_reported_as_new(self):
        result = compare_configs('ARGS="--blob=a:0x00\n--blob=b:0x11"',
                                 'ARGS="--blob=b:0x11\n--blob=a:0x00"')
        self.assertEqual(result.summary, ("Изменено", "• Порядок параметров в ARGS"))

    def test_duplicate_count_and_changed_value(self):
        result = compare_configs('ISP_INTERFACE="eth3"\n--lua-init=one',
                                 'ISP_INTERFACE="eth4"\n--lua-init=one\n--lua-init=two')
        self.assertIn("• Команды при запуске — встроенная команда", result.summary)
        self.assertIn("• Сетевой интерфейс — eth3 → eth4", result.summary)
