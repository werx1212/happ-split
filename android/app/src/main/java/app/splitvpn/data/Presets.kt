package app.splitvpn.data

/** Наборы «сайтов напрямую» — те же, что в Happ Split для компьютера. */
object Presets {
    data class Preset(val id: String, val title: String, val desc: String, val hosts: List<String>)

    val all = listOf(
        Preset(
            "banks", "Банки и госуслуги напрямую",
            "Многие российские банки и госсайты не открываются или блокируют вход через VPN.",
            listOf("*.gosuslugi.ru", "*.gu-st.ru", "*.gov.ru", "*.nalog.gov.ru", "*.nalog.ru", "*.mos.ru", "*.pfr.gov.ru",
                "*.sfr.gov.ru", "*.fss.ru", "*.emias.info", "*.mvd.ru", "*.gibdd.ru", "*.rzd.ru", "*.pochta.ru", "*.sberbank.ru", "*.sber.ru", "*.tbank.ru",
                "*.tinkoff.ru", "*.vtb.ru", "*.alfabank.ru", "*.raiffeisen.ru", "*.gazprombank.ru",
                "*.pochtabank.ru", "*.sovcombank.ru", "*.nspk.ru", "*.cbr.ru", "*.mironline.ru", "*.ozon.bank", "*.sbp.nspk.ru",
                "*.sberbank.com", "*.online.sberbank.ru", "*.tinkoff.ru", "*.tcsbank.ru", "*.vtb.com", "*.alfa-bank.ru"),
        ),
        Preset(
            "ru_services", "Российские сервисы напрямую",
            "Яндекс, VK, маркетплейсы и стриминги работают быстрее и без капчи напрямую.",
            listOf("*.yandex.ru", "*.yandex.net", "*.ya.ru", "*.yastatic.net", "*.vk.com", "*.vk.ru",
                "*.userapi.com", "*.mail.ru", "*.ok.ru", "*.ozon.ru", "*.wildberries.ru", "*.wb.ru",
                "*.avito.ru", "*.kinopoisk.ru", "*.rutube.ru", "*.dzen.ru", "*.2gis.ru", "*.hh.ru"),
        ),
    )

    fun hostsOf(id: String) = all.firstOrNull { it.id == id }?.hosts ?: emptyList()

    /** Приложения, которым обычно лучше напрямую (подсказка в списке приложений). */
    val directAppHints = listOf(
        "ru.sberbankmobile", "ru.vtb24.mobilebanking.android", "com.idamob.tinkoff.android", "ru.alfabank.mobile.android",
        "ru.gosuslugi.goskey", "ru.rostel", "ru.yandex.taxi", "ru.yandex.searchplugin", "com.yandex.browser",
        "ru.ozon.app.android", "com.wildberries.ru", "com.avito.android", "com.vkontakte.android", "ru.mail.mailapp",
        "ru.mts.mymts", "ru.megafon.mlk", "ru.beeline.services", "ru.tele2.mytele2",
    )
}
