"use client";

import { GuidePage, Note, Part, Step, UI } from "../parts";

export default function AdminGuide() {
  return (
    <GuidePage who="राज्य / ज़िला प्रशासक · State / district administrator" hi="प्रशासन: खाते, कैमरे, नियम, भुगतान" en="Administration: accounts, cameras, rules, payments">
      <Note
        hi={<>सब कुछ <UI hi="प्रशासन" en="Administration" /> में है, आपके क्षेत्र तक सीमित, और हर बदलाव ऑडिट लॉग में दर्ज होता है। प्रशासक मामलों का निर्णय नहीं करते: जो खाते बनाता है वह चालान जारी नहीं कर सकता।</>}
        en={<>Everything is under Administration, limited to your area, and every change is recorded in the audit log. Administrators do not decide cases: whoever creates accounts cannot issue challans.</>}
      />

      <Part id="officers" hi="1. अधिकारी और भूमिकाएँ" en="1. Officers and roles">
        <Step n={1} hi={<><UI hi="अधिकारी और भूमिकाएँ" en="Officers and roles" /> → <UI hi="खाता बनाएँ" en="Create account" />। आप अपनी भूमिका तक और अपने क्षेत्र के भीतर ही भूमिका दे सकते हैं। <UI hi="हर भूमिका क्या कर सकती है" en="What each role can do" /> में सूची है: समीक्षक निर्णय करते हैं, पर्यवेक्षक गश्त योजना भी देखते हैं, ऑडिटर केवल पढ़ते हैं, फ़ील्ड स्टाफ़ कोई मामला नहीं देखते।</>}
          en={<>Officers and roles → Create account. You can give a role up to your own, inside your own area. What each role can do lists them: reviewers decide, supervisors also see the patrol plan, auditors only read, field staff see no cases.</>} />
        <Step n={2} hi={<>भूला पासवर्ड: <UI hi="पासवर्ड रीसेट करें" en="Reset password" />। खोया फ़ोन: <UI hi="दो-चरण लॉगिन रीसेट करें (फ़ोन खो गया)" en="Reset two-step sign-in (lost phone)" />। अलर्ट पाने के लिए राज्य प्रशासक अपना मोबाइल यहाँ जोड़ें।</>}
          en={<>Forgotten password: Reset password. Lost phone: Reset two-step sign-in (lost phone). State administrators add their own mobile here to receive server alerts.</>} />
      </Part>

      <Part id="cameras" hi="2. कैमरे और स्थान" en="2. Cameras and locations">
        <Step n={3} hi={<><UI hi="कैमरे और स्थान" en="Cameras and locations" /> → <UI hi="कैमरा जोड़ें" en="Add camera" />। फिर कैमरे के पास खड़े होकर <UI hi="सर्वे" en="Survey" /> और <UI hi="स्थिति सहेजें" en="Save position" />। सर्वे के बिना कैमरा चालान नहीं दे सकता (<UI hi="सर्वे नहीं: चालान नहीं" en="Not surveyed: no challans" />)।</>}
          en={<>Cameras and locations → Add camera. Then, standing at the camera, Survey and Save position. Without a survey a camera gives no challans (Not surveyed: no challans).</>} />
        <Step n={4} hi={<><UI hi="लेन" en="Lanes" /> में हर लेन और उसकी सही दिशा बनाएँ (गलत दिशा के लिए)। <UI hi="चौराहा" en="Junction" /> में स्टॉप लाइन और सिग्नल लैंप दोनों चिह्नित करें (लाल बत्ती और स्टॉप लाइन के मामलों के लिए दोनों ज़रूरी), और नो-पार्किंग क्षेत्र। कैमरा हिले तो फिर से चिह्नित करें।</>}
          en={<>In Lanes, draw each lane and its right direction (for wrong-side driving). In Junction, mark the stop line and the signal lamp (red-light and stop-line cases need both), and no-parking zones. If the camera moves, mark it again.</>} />
      </Part>

      <Part id="rules" hi="3. नियम और मॉड्यूल (अधिकतर केवल राज्य प्रशासक)" en="3. Rules and modules (mostly state administrators only)">
        <Step n={5} hi={<><UI hi="चेतावनी अवधि" en="Warning period" />: इस तारीख तक स्वीकृत मामलों में जुर्माने की जगह चेतावनी जाती है। कम से कम 60 दिन, पहले से घोषित।</>}
          en={<>Warning period: until this date approved cases send a warning instead of a fine. At least 60 days, announced in advance.</>} />
        <Step n={6} hi={<><UI hi="नागरिक रिपोर्ट से चालान" en="Challans from citizen reports" /> शुरू में बंद है। राज्य की अधिसूचना (संख्या और तारीख) दर्ज करके ही चालू करें।</>}
          en={<>Challans from citizen reports is off at first. Turn it on only with the state&apos;s notification (number and date) recorded.</>} />
        <Step n={7} hi={<><UI hi="नागरिक रिपोर्ट के लिए पुरस्कार" en="Rewards for citizen reports" /> शुरू में बंद है, और कोई राशि पहले से तय नहीं। सरकारी आदेश, राशि, हर महीने प्रति मोबाइल अधिकतम पुरस्कार भरें, फिर <UI hi="चालू करें" en="Turn on" />। नागरिक UPI ID देकर दावा करते हैं। <UI hi="भुगतान सूची बनाएँ" en="Make payment list" /> से CSV बनती है (इसमें UPI ID हैं: केवल भुगतान कार्यालय को दें, फिर हटा दें)। भुगतान के बाद <UI hi="कोषागार / बैंक संदर्भ" en="Treasury / bank reference" /> डालकर <UI hi="भुगतान हुआ दर्ज करें" en="Mark paid" />। इस प्रणाली से कोई पैसा नहीं जाता।</>}
          en={<>Rewards for citizen reports is off at first, with no amount set. Fill in the government order, the amount and the most rewards per mobile each month, then Turn on. Citizens claim with a UPI ID. Make payment list gives a CSV (it holds UPI IDs: give it only to the paying office, then delete it). After payment, type the Treasury / bank reference and Mark paid. No money moves through this system.</>} />
        <Step n={8} hi={<><UI hi="सार्वजनिक डैशबोर्ड" en="Public dashboard" />: केवल गिनती, कोई वाहन या व्यक्ति नहीं; <UI hi="प्रकाशित करें" en="Publish" /> से सबके लिए खुलता है। <UI hi="निजी डेटा कितने समय रखा जाता है" en="How long personal data is kept" />: अवधियाँ कानूनी न्यूनतम से कम नहीं हो सकतीं।</>}
          en={<>Public dashboard: counts only, no vehicle or person; Publish opens it to everyone. How long personal data is kept: periods cannot go below the legal floors.</>} />
        <Step n={9} hi={<><UI hi="हर अधिकारी के लिए दो-चरण लॉगिन" en="Two-step sign-in for every officer" /> शुरू में बंद है। असली अधिकारियों के काम शुरू करने से पहले चालू करें। पहले अपना दो-चरणीय साइन-इन सेट करें (बाएँ मेनू में <UI hi="पासवर्ड" en="Password" />), वरना प्रणाली चालू नहीं करने देती।</>}
          en={<>Two-step sign-in for every officer is off at first. Switch it on before real officers start. Set up your own two-step sign-in first (Password in the left menu), or the system will not let you switch it on.</>} />
      </Part>

      <Part id="nic" hi="4. NIC, ऑडिट, सर्वर" en="4. NIC, audit, server">
        <Step n={10} hi={<><UI hi="NIC ई-चालान के लिए सौंपने वाली फ़ाइलें" en="Hand-over files for NIC e-Challan" />: <UI hi="फ़ाइल बनाएँ" en="Make a file" />, NIC पोर्टल पर अपलोड करें, <UI hi="मैंने अपलोड कर दिया" en="I uploaded it" />, फिर NIC का एक्सपोर्ट <UI hi="NIC नंबर…" en="NIC numbers…" /> में। जुर्माना NIC पर ही भरा जाता है: हर महीने <UI hi="भुगतान रिपोर्ट अपलोड करें" en="Upload payment report" />।</>}
          en={<>Hand-over files for NIC e-Challan: Make a file, upload it on the NIC portal, I uploaded it, then NIC&apos;s export under NIC numbers…. Fines are paid on NIC only: Upload payment report every month.</>} />
        <Step n={11} hi={<><UI hi="ऑडिट लॉग" en="Audit log" /> में हर साइन-इन, निर्णय, मामला खोलना और सेटिंग बदलाव है। <UI hi="श्रृंखला जाँचें" en="Check the chain" /> बताता है कि कोई प्रविष्टि बदली या हटाई तो नहीं गई।</>}
          en={<>The Audit log holds every sign-in, decision, case opened and settings change. Check the chain shows that no entry was changed or removed.</>} />
        <Step n={12} hi={<><UI hi="सर्वर की स्थिति" en="Server health" />: डिस्क, रात का बैकअप, संदेश, NIC फ़ाइलें, और <UI hi="रीस्टोर अभ्यास" en="Restore drill" />, जो हर महीने की 1 तारीख को बैकअप वापस लाकर जाँचता है। समस्या पर राज्य प्रशासकों को SMS जाता है। बैकअप कुंजी इस सर्वर से बाहर सुरक्षित रखें (docs/INSTALL.md)।</>}
          en={<>Server health: disk, the nightly backup, messages, NIC files, and the Restore drill, which restores a backup on the 1st of each month and checks it. Problems are sent by SMS to state administrators. Keep the backup key off this server (docs/INSTALL.md).</>} />
      </Part>

      <Note
        hi={<>Indicus के मालिक खाते पर MFA (दो-चरणीय लॉगिन) चालू रखें: वह खाता संदेश और AI कनेक्शन नियंत्रित करता है।</>}
        en={<>Keep MFA (two-step sign-in) on for the Indicus owner account: it controls the messaging and AI connections.</>}
      />
    </GuidePage>
  );
}
