//+------------------------------------------------------------------+
//| AZZAM7_VIP_711_RECEIVER.mq5                                       |
//| Guarded local MT5 receiver. Live trading OFF by default.          |
//+------------------------------------------------------------------+
#property strict
#property version "0.20"
#property description "AZZAM7_VIP_711 guarded MT5 receiver"

#include <Trade/Trade.mqh>

input string InpBridgeBaseUrl="http://127.0.0.1:8080";
input string InpBridgeToken="CHANGE_ME";
input long InpAllowedLogin=28913565;
input string InpAllowedServer="Weltrade-Real";
input string InpTradeSymbol="XAUUSD";
input double InpFixedLot=0.01;
input int InpPollSeconds=2;
input ulong InpMagicNumber=7112026;
input int InpMaxDeviationPoints=30;
input bool InpEnableLiveTrading=false; // Explicit manual enable required after testing.

CTrade trade;
bool g_busy=false;

string JsonString(const string json,const string key)
{
   string needle="\""+key+"\":";
   int p=StringFind(json,needle); if(p<0) return "";
   p+=StringLen(needle);
   while(p<StringLen(json) && StringGetCharacter(json,p)==' ') p++;
   if(p>=StringLen(json) || StringGetCharacter(json,p)!='"') return "";
   p++;
   string out=""; bool esc=false;
   for(int i=p;i<StringLen(json);i++)
   {
      ushort c=StringGetCharacter(json,i);
      if(esc){out+=ShortToString(c);esc=false;continue;}
      if(c=='\\'){esc=true;continue;}
      if(c=='"') break;
      out+=ShortToString(c);
   }
   return out;
}

double JsonNumber(const string json,const string key,const double fallback)
{
   string needle="\""+key+"\":";
   int p=StringFind(json,needle); if(p<0) return fallback;
   p+=StringLen(needle);
   while(p<StringLen(json) && StringGetCharacter(json,p)==' ') p++;
   int e=p;
   while(e<StringLen(json))
   {
      ushort c=StringGetCharacter(json,e);
      if((c>='0'&&c<='9')||c=='-'||c=='.') e++; else break;
   }
   if(e==p) return fallback;
   return StringToDouble(StringSubstr(json,p,e-p));
}

bool HttpRequest(const string method,const string path,const string body,string &response)
{
   char data[],result[];
   StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(ArraySize(data)>0) ArrayResize(data,ArraySize(data)-1);
   string headers="Authorization: Bearer "+InpBridgeToken+"\r\nContent-Type: application/json\r\n";
   string response_headers;
   ResetLastError();
   int code=WebRequest(method,InpBridgeBaseUrl+path,headers,7000,data,result,response_headers);
   if(code==-1)
   {
      Print("AZZAM7 WebRequest error=",GetLastError(),
            ". Add ",InpBridgeBaseUrl," to MT5 allowed WebRequest URLs.");
      return false;
   }
   response=CharArrayToString(result,0,-1,CP_UTF8);
   if(code<200 || code>=300){Print("AZZAM7 HTTP ",code,": ",response);return false;}
   return true;
}

bool AccountIsAllowed()
{
   return ((long)AccountInfoInteger(ACCOUNT_LOGIN)==InpAllowedLogin &&
           AccountInfoString(ACCOUNT_SERVER)==InpAllowedServer &&
           _Symbol==InpTradeSymbol &&
           InpFixedLot>0.0);
}

void SendResult(const string id,const string status,const string message,const ulong ticket=0)
{
   string body="{\"command_id\":\""+id+"\",\"status\":\""+status+
      "\",\"message\":\""+message+"\",\"details\":{\"ticket\":"+IntegerToString((long)ticket)+"}}";
   string response;
   HttpRequest("POST","/bridge/result",body,response);
}

bool ValidStops(const ENUM_ORDER_TYPE type,const double price,const double sl,const double tp)
{
   if(sl<=0 || tp<=0) return false;
   if(type==ORDER_TYPE_BUY) return (sl<price && tp>price);
   if(type==ORDER_TYPE_SELL) return (sl>price && tp<price);
   return false;
}

void ProcessCommand(const string item)
{
   string id=JsonString(item,"id");
   string action=JsonString(item,"action");
   string symbol=JsonString(item,"symbol");
   if(id=="") return;

   // Do not process the same command twice in this terminal session.
   string gv="AZ7_"+StringSubstr(id,0,48);
   if(GlobalVariableCheck(gv))
   {
      SendResult(id,"duplicate","Command already handled in this terminal session.");
      return;
   }
   GlobalVariableSet(gv,(double)TimeCurrent());

   if(!InpEnableLiveTrading)
   {
      SendResult(id,"blocked","Live trading is disabled in EA inputs.");
      return;
   }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ||
      !MQLInfoInteger(MQL_TRADE_ALLOWED))
   {
      SendResult(id,"blocked","Terminal connection or Algo Trading permission is disabled.");
      return;
   }
   if(!AccountIsAllowed() || symbol!=InpTradeSymbol)
   {
      SendResult(id,"blocked","Account, server, chart symbol, or command symbol mismatch.");
      return;
   }

   double sl=JsonNumber(item,"sl",0.0);
   double tp=JsonNumber(item,"tp",0.0);
   double volume=JsonNumber(item,"volume",InpFixedLot);
   double minlot=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double maxlot=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   if(volume<minlot || volume>maxlot || step<=0 ||
      MathAbs(volume/step-MathRound(volume/step))>0.000001)
   {
      SendResult(id,"rejected","Volume is outside broker limits or volume step.");
      return;
   }

   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpMaxDeviationPoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   bool sent=false;
   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK);
   double bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   if(action=="market_buy")
   {
      if(!ValidStops(ORDER_TYPE_BUY,ask,sl,tp))
      {SendResult(id,"rejected","BUY requires SL below ask and TP above ask.");return;}
      sent=trade.Buy(volume,_Symbol,0.0,sl,tp,"AZZAM7_VIP_711");
   }
   else if(action=="market_sell")
   {
      if(!ValidStops(ORDER_TYPE_SELL,bid,sl,tp))
      {SendResult(id,"rejected","SELL requires SL above bid and TP below bid.");return;}
      sent=trade.Sell(volume,_Symbol,0.0,sl,tp,"AZZAM7_VIP_711");
   }
   else
   {
      SendResult(id,"rejected","Unsupported action. Only market_buy and market_sell are enabled.");
      return;
   }

   uint rc=trade.ResultRetcode();
   bool confirmed=sent && (rc==TRADE_RETCODE_DONE || rc==TRADE_RETCODE_DONE_PARTIAL);
   if(confirmed)
   {
      ulong ticket=trade.ResultOrder();
      SendResult(id,"executed","Trade accepted by MT5. Verify the position in the terminal.",ticket);
      Print("AZZAM7 execution confirmed. action=",action," ticket=",ticket);
   }
   else
   {
      SendResult(id,"rejected","MT5 rejected trade. Retcode="+IntegerToString((int)rc)+
         " "+trade.ResultRetcodeDescription());
      Print("AZZAM7 trade rejected: ",rc," ",trade.ResultRetcodeDescription());
   }
}

void PollBridge()
{
   if(g_busy || InpBridgeToken=="" || InpBridgeToken=="CHANGE_ME") return;
   g_busy=true;
   string response;
   if(HttpRequest("GET","/bridge/next","",response) && StringFind(response,"\"command\":null")<0)
   {
      int p=StringFind(response,"\"command\":");
      if(p>=0)
      {
         string item=StringSubstr(response,p+10);
         int end=StringFind(item,"}}");
         if(end>0) item=StringSubstr(item,0,end+1);
         ProcessCommand(item);
      }
   }
   g_busy=false;
}

int OnInit()
{
   if(InpPollSeconds<1 || InpFixedLot<=0) return INIT_PARAMETERS_INCORRECT;
   if(!AccountIsAllowed()) Print("WARNING: configured account/server/chart mismatch; all orders will be blocked.");
   EventSetTimer(InpPollSeconds);
   Print("AZZAM7_VIP_711 receiver v0.20 started. LIVE=",InpEnableLiveTrading,
      " login=",AccountInfoInteger(ACCOUNT_LOGIN)," server=",AccountInfoString(ACCOUNT_SERVER),
      " symbol=",_Symbol," lot=",DoubleToString(InpFixedLot,2));
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();Print("AZZAM7 receiver stopped: ",reason);}
void OnTimer(){PollBridge();}
void OnTick(){}
//+------------------------------------------------------------------+
