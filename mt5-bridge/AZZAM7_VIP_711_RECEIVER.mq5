//+------------------------------------------------------------------+
//| AZZAM7_VIP_711_RECEIVER.mq5                                       |
//| Local bridge receiver - guarded execution build                  |
//| Default: LIVE TRADING DISABLED                                   |
//+------------------------------------------------------------------+
#property strict
#property version   "0.10"
#property description "AZZAM7_VIP_711 local bridge receiver"

#include <Trade/Trade.mqh>

input string InpBridgeBaseUrl = "http://127.0.0.1:8080";
input string InpBridgeToken = "CHANGE_ME";
input long   InpAllowedLogin = 28913565;
input string InpAllowedServer = "Weltrade-Real";
input string InpTradeSymbol = "XAUUSD";
input double InpFixedLot = 0.01;
input int    InpPollSeconds = 2;
input ulong  InpMagicNumber = 7112026;
input int    InpMaxDeviationPoints = 30;
input bool   InpEnableLiveTrading = false; // Keep false until verified and explicitly approved.

CTrade trade;
bool g_busy = false;
datetime g_last_poll = 0;

//--- Find a simple JSON string property. Handles common escaped quotes minimally.
string JsonString(const string json,const string key)
{
   string needle = "\"" + key + "\":";
   int p = StringFind(json,needle);
   if(p < 0) return "";
   p += StringLen(needle);
   while(p < StringLen(json) && (StringGetCharacter(json,p)==' ')) p++;
   if(p >= StringLen(json) || StringGetCharacter(json,p)!='"') return "";
   p++;
   string out = "";
   bool escaped = false;
   for(int i=p;i<StringLen(json);i++)
   {
      ushort c = StringGetCharacter(json,i);
      if(escaped) { out += CharToString((uchar)c); escaped=false; continue; }
      if(c=='\\') { escaped=true; continue; }
      if(c=='"') break;
      out += ShortToString(c);
   }
   return out;
}

double JsonNumber(const string json,const string key,const double fallback)
{
   string needle = "\"" + key + "\":";
   int p = StringFind(json,needle);
   if(p < 0) return fallback;
   p += StringLen(needle);
   while(p < StringLen(json) && StringGetCharacter(json,p)==' ') p++;
   int e=p;
   while(e<StringLen(json))
   {
      ushort c=StringGetCharacter(json,e);
      if((c>='0' && c<='9') || c=='-' || c=='.') e++; else break;
   }
   if(e==p) return fallback;
   return StringToDouble(StringSubstr(json,p,e-p));
}

bool HttpRequest(const string method,const string path,const string body,string &response)
{
   char data[], result[];
   string headers = "Authorization: Bearer " + InpBridgeToken + "\r\nContent-Type: application/json\r\n";
   StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(ArraySize(data)>0) ArrayResize(data,ArraySize(data)-1);
   string response_headers;
   ResetLastError();
   int code = WebRequest(method,InpBridgeBaseUrl+path,headers,7000,data,result,response_headers);
   if(code == -1)
   {
      Print("AZZAM7 bridge WebRequest failed. Error=",GetLastError(),
            ". Add ",InpBridgeBaseUrl," to MT5 Tools > Options > Expert Advisors > allowed URLs.");
      return false;
   }
   response = CharArrayToString(result,0,-1,CP_UTF8);
   if(code < 200 || code >= 300)
   {
      Print("AZZAM7 bridge HTTP status=",code," body=",response);
      return false;
   }
   return true;
}

bool AccountIsAllowed()
{
   if((long)AccountInfoInteger(ACCOUNT_LOGIN) != InpAllowedLogin)
   {
      Print("BLOCKED: wrong account login.");
      return false;
   }
   if(AccountInfoString(ACCOUNT_SERVER) != InpAllowedServer)
   {
      Print("BLOCKED: wrong trade server.");
      return false;
   }
   if(_Symbol != InpTradeSymbol)
   {
      Print("BLOCKED: attach EA to ",InpTradeSymbol," chart only.");
      return false;
   }
   if(InpFixedLot <= 0.0)
   {
      Print("BLOCKED: invalid fixed lot.");
      return false;
   }
   return true;
}

void SendResult(const string command_id,const string status,const string message)
{
   string body = "{\"command_id\":\""+command_id+"\",\"status\":\""+status+
                 "\",\"message\":\""+message+"\",\"details\":{}}";
   string response;
   HttpRequest("POST","/bridge/result",body,response);
}

void ProcessCommand(const string envelope)
{
   string command_id = JsonString(envelope,"id");
   string action = JsonString(envelope,"action");
   string payload = JsonString(envelope,"text");
   if(command_id=="") return;

   // Telegram text is deliberately not interpreted as a trade instruction yet.
   // Structured command actions will be enabled only after parser and tests are reviewed.
   if(action=="telegram_text")
   {
      Print("AZZAM7 received Telegram text (not executed): ",payload);
      SendResult(command_id,"received","Telegram text received; no MT5 action was executed.");
      return;
   }

   if(!InpEnableLiveTrading)
   {
      SendResult(command_id,"blocked","Live trading is disabled in EA inputs.");
      return;
   }
   if(!AccountIsAllowed())
   {
      SendResult(command_id,"blocked","Account, server, symbol, or lot validation failed.");
      return;
   }

   // Fail closed until a validated structured command parser is installed.
   SendResult(command_id,"rejected","Unsupported command format. No trade was sent.");
}

void PollBridge()
{
   if(g_busy || InpBridgeToken=="CHANGE_ME" || InpBridgeToken=="") return;
   g_busy = true;
   string response;
   if(HttpRequest("GET","/bridge/next","",response))
   {
      if(StringFind(response,"\"command\":null")<0)
      {
         int p=StringFind(response,"\"command\":");
         if(p>=0)
         {
            string envelope=StringSubstr(response,p+10);
            // The API response ends with one closing brace after the command object.
            int last=StringFind(envelope,"}}");
            if(last>0) envelope=StringSubstr(envelope,0,last+1);
            ProcessCommand(envelope);
         }
      }
   }
   g_busy = false;
}

int OnInit()
{
   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpMaxDeviationPoints);
   if(InpPollSeconds<1) return INIT_PARAMETERS_INCORRECT;
   if(!AccountIsAllowed())
      Print("Receiver initialized in restricted mode; verify account/server/chart inputs.");
   EventSetTimer(InpPollSeconds);
   Print("AZZAM7_VIP_711 receiver started. LIVE=",InpEnableLiveTrading,
         " | account=",AccountInfoInteger(ACCOUNT_LOGIN),
         " | server=",AccountInfoString(ACCOUNT_SERVER),
         " | symbol=",_Symbol," | lot=",DoubleToString(InpFixedLot,2));
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   Print("AZZAM7_VIP_711 receiver stopped. reason=",reason);
}

void OnTimer()
{
   PollBridge();
}

void OnTick()
{
   // Polling is timer-based; no trading logic is executed on ticks.
}
//+------------------------------------------------------------------+
