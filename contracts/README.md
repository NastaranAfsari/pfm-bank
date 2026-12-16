<div dir="rtl">

# قرارداد هوشمند ثبت رضایت

`ConsentRegistry.sol` نسخه قرارداد هوشمند دفتر ثبت رضایت (`pfm/ledger.py`) است. فقط حساب بانک، یعنی حسابی که قرارداد را مستقر کرده، می‌تواند رضایت را ثبت یا لغو کند. هر تغییر یک رویداد `ConsentChanged` منتشر می‌کند و در تاریخچه قرارداد می‌ماند.

شناسه مشتری به صورت مستقیم ذخیره نمی‌شود و به جای آن هش آن (`bytes32`) ثبت می‌شود.

## اجرا در Remix

1. وارد [Remix](https://remix.ethereum.org) شوید و فایل `ConsentRegistry.sol` را در آن بسازید.
2. در بخش **Solidity Compiler** نسخه `0.8.20` یا بالاتر را انتخاب کنید و **Compile** بزنید.
3. در بخش **Deploy & Run Transactions** محیط `Remix VM` را انتخاب کنید و **Deploy** بزنید.
4. تابع `grant` را با مقادیر نمونه زیر اجرا کنید و سپس `hasConsent` را با همان مقادیر صدا بزنید.

| مقدار | bytes32 |
| --- | --- |
| subject نمونه | `0x66a715b7f95470402b0f89c0932f28c05aa0ad66d331ad014d40b46878dc03ac` |
| scope: `analytics` | `0x3fdbd17cead3ecfb37763e5ab06b1af4d166e44012e5a50d75711460f00454d9` |
| scope: `forecast` | `0x513a6d19ef4581c264d9142eb2570c36bc2b3c546d42ee41fd0b6dd71fd60a61` |
| scope: `offers` | `0xaf93d49fab1b79097345b6a1bf99d8829463e42e5e36d53a6c76cd2ad8d8afc9` |

مقدار scope همان `keccak256` نام دسترسی است.

</div>
